"""LibreOffice headless conversion with isolated per-file profiles."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .models import IssueCode
from .staging import _rmtree_force

_IMPRESS_OPTIONS = {
    "ExportHiddenSlides": {"type": "boolean", "value": "false"},
    "ExportNotesPages": {"type": "boolean", "value": "false"},
}

_FILTERS = {
    ".docx": ("writer_pdf_Export", {}),
    ".doc": ("writer_pdf_Export", {}),
    ".odt": ("writer_pdf_Export", {}),
    ".rtf": ("writer_pdf_Export", {}),
    ".xlsx": ("calc_pdf_Export", {}),
    ".xls": ("calc_pdf_Export", {}),
    ".ods": ("calc_pdf_Export", {}),
    ".pptx": ("impress_pdf_Export", _IMPRESS_OPTIONS),
    ".ppt": ("impress_pdf_Export", _IMPRESS_OPTIONS),
    ".odp": ("impress_pdf_Export", _IMPRESS_OPTIONS),
}
DEFAULT_TIMEOUT_SECONDS = 180
_TEMPLATE_PROFILE_LOCK = threading.Lock()


def _template_profile_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "OfficeFlow" / "lo-template-profile"
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "officeflow" / "lo-template-profile"


def _seed_isolated_profile(profile_dir: Path) -> bool:
    """Copy warm pre-initialized LibreOffice user profile to avoid cold-start overhead."""
    with _TEMPLATE_PROFILE_LOCK:
        tpl = _template_profile_dir()
        ready_marker = tpl / ".ready"
        if not ready_marker.is_file():
            return False
        try:
            shutil.copytree(
                tpl,
                profile_dir,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".lock", "*.lock", ".ready", "backup", "temp"),
            )
            return True
        except OSError:
            return False


def _save_template_profile(profile_dir: Path) -> None:
    """Save a successful LibreOffice profile once so subsequent runs start 2-4x faster."""
    tpl = _template_profile_dir()
    ready_marker = tpl / ".ready"
    if ready_marker.is_file():
        return
    with _TEMPLATE_PROFILE_LOCK:
        if ready_marker.is_file():
            return
        tmp_dst = tpl.with_name(f"{tpl.name}.tmp-{os.getpid()}")
        try:
            _rmtree_force(tmp_dst)
            tpl.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                profile_dir,
                tmp_dst,
                ignore=shutil.ignore_patterns(".lock", "*.lock", "backup", "temp"),
            )
            (tmp_dst / ".ready").write_text("ok", encoding="utf-8")
            _rmtree_force(tpl)
            tmp_dst.rename(tpl)
        except OSError:
            _rmtree_force(tmp_dst)


class ConversionError(RuntimeError):
    def __init__(self, message_vi: str, issue_code: IssueCode = IssueCode.CONVERSION_FAILED):
        super().__init__(message_vi)
        self.issue_code = issue_code
        self.message_vi = message_vi


@dataclass(slots=True)
class ConversionResult:
    pdf_path: Path
    page_count: int
    searchable_text_chars: int | None = None


def find_libreoffice() -> str | None:
    """Find soffice from PATH or common Windows install folders."""
    configured = os.environ.get("OFFICEFLOW_SOFFICE")
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())

    for executable in ("soffice", "soffice.exe", "libreoffice"):
        found = shutil.which(executable)
        if found:
            return found

    program_roots = {
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramW6432"),
        str(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs"),
    }
    program_roots.discard(None)
    for root in program_roots:
        candidate = Path(root) / "LibreOffice" / "program" / "soffice.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def _locate_converted_pdf(output_dir: Path, expected_pdf: Path) -> Path | None:
    """Locate the PDF written by LibreOffice, tolerating Unicode normalization differences."""
    if expected_pdf.is_file() and expected_pdf.stat().st_size > 0:
        return expected_pdf
    pdfs = sorted(
        (p for p in output_dir.glob("*.pdf") if p.is_file() and p.stat().st_size > 0),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return pdfs[0] if pdfs else None


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=10,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return
        except Exception:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            return
        except Exception:
            pass
    try:
        proc.kill()
    except Exception:
        pass


class LibreOfficeConverter:
    def __init__(self, executable: str | None = None, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS):
        self.executable = executable or find_libreoffice()
        self.timeout_seconds = timeout_seconds
        if not self.executable:
            raise FileNotFoundError("Không tìm thấy LibreOffice (soffice).")

    def _run_soffice(
        self,
        source_path: Path,
        output_dir: Path,
        convert_arg: str,
        *,
        cancel_event: threading.Event | None = None,
    ) -> tuple[int, str, str, Path | None]:
        profile_dir = Path(tempfile.mkdtemp(prefix="lo-p-"))
        used_warm_tpl = _seed_isolated_profile(profile_dir)
        expected_pdf = output_dir / f"{source_path.stem}.pdf"
        env = os.environ.copy()
        env["SAL_DISABLE_OPENCL"] = "1"
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise ConversionError("Tác vụ đã bị hủy theo yêu cầu.")

            args = [
                self.executable,
                "--headless",
                "--invisible",
                "--nofirststartwizard",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                "--norestore",
                f"-env:UserInstallation={profile_dir.as_uri()}",
                "--convert-to",
                convert_arg,
                "--outdir",
                str(output_dir),
                str(source_path),
            ]
            try:
                proc = subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    shell=False,
                    env=env,
                    start_new_session=(os.name != "nt"),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                raise ConversionError("Không khởi chạy được LibreOffice để chuyển tệp.") from exc

            deadline = time.monotonic() + float(self.timeout_seconds)
            stdout, stderr = "", ""
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    _kill_process_tree(proc)
                    try:
                        proc.communicate(timeout=3)
                    except Exception:
                        pass
                    raise ConversionError("Tác vụ đã bị hủy theo yêu cầu.")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    _kill_process_tree(proc)
                    try:
                        proc.communicate(timeout=3)
                    except Exception:
                        pass
                    raise ConversionError(
                        f"Quá thời gian chờ {self.timeout_seconds} giây; hãy thử chuyển riêng tệp này."
                    )
                try:
                    stdout, stderr = proc.communicate(timeout=min(0.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue

            found_pdf = _locate_converted_pdf(output_dir, expected_pdf)
            if (proc.returncode or 0) == 0 and found_pdf is not None and not used_warm_tpl:
                _save_template_profile(profile_dir)
            return proc.returncode or 0, stdout or "", stderr or "", found_pdf
        finally:
            _rmtree_force(profile_dir)

    def convert_to_pdf(
        self,
        source_path: Path,
        output_dir: Path,
        *,
        cancel_event: threading.Event | None = None,
    ) -> ConversionResult:
        extension = source_path.suffix.casefold()
        if extension not in _FILTERS:
            raise ConversionError("Định dạng này chưa được hỗ trợ.", IssueCode.UNSUPPORTED_TYPE)

        filter_name, filter_options = _FILTERS[extension]
        filter_argument = f"pdf:{filter_name}"
        if filter_options:
            filter_argument += f":{json.dumps(filter_options, separators=(',', ':'))}"

        output_dir.mkdir(parents=True, exist_ok=True)
        returncode, stdout, stderr, found_pdf = self._run_soffice(
            source_path, output_dir, filter_argument, cancel_event=cancel_event
        )

        def _looks_like_password_error(raw_stderr: str, raw_stdout: str) -> bool:
            src_name_low = source_path.name.casefold()
            combined = f"{raw_stderr}\n{raw_stdout}".casefold().replace(src_name_low, "")
            return (
                "password" in combined
                or "encrypted" in combined
                or "is protected" in combined
                or "write-protected" in combined
            )

        # Check for password/encryption errors BEFORE retrying fallback (saves CPU & time)
        if returncode != 0 or found_pdf is None:
            if _looks_like_password_error(stderr, stdout):
                raise ConversionError(
                    "LibreOffice không mở được tệp; tệp có thể được bảo vệ bằng mật khẩu.",
                    IssueCode.PASSWORD_PROTECTED,
                )
            # Fallback: retry with auto-detected "pdf" filter for Word/Excel/HTML-as-.doc edge cases,
            # while NEVER dropping Impress hidden-slide/notes exclusion options (FR-010).
            if extension not in {".pptx", ".ppt", ".odp"} and filter_argument != "pdf":
                if found_pdf is not None:
                    try:
                        found_pdf.unlink(missing_ok=True)
                    except OSError:
                        pass
                returncode, stdout, stderr, found_pdf = self._run_soffice(
                    source_path, output_dir, "pdf", cancel_event=cancel_event
                )

        if returncode != 0 or found_pdf is None:
            if _looks_like_password_error(stderr, stdout):
                raise ConversionError(
                    "LibreOffice không mở được tệp; tệp có thể được bảo vệ bằng mật khẩu.",
                    IssueCode.PASSWORD_PROTECTED,
                )
            raise ConversionError(
                "LibreOffice không tạo được PDF. Hãy kiểm tra tệp nguồn có bị hỏng, khóa mật khẩu "
                "hoặc đang bị lỗi định dạng không."
            )

        try:
            with found_pdf.open("rb") as pdf_file:
                if pdf_file.read(5) != b"%PDF-":
                    raise ConversionError("Kết quả không phải là tệp PDF hợp lệ.")
            reader = PdfReader(str(found_pdf), strict=False)
            if reader.is_encrypted:
                raise ConversionError("PDF tạo ra đang bị khóa và không thể xem trước.")
            page_count = len(reader.pages)
            if page_count < 1:
                raise ConversionError("PDF tạo ra không có trang để xem.")
        except (OSError, PdfReadError, ValueError) as exc:
            raise ConversionError("PDF tạo ra không đọc được hoặc bị hỏng.") from exc

        return ConversionResult(pdf_path=found_pdf, page_count=page_count)
