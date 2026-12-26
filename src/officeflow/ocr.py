"""Local OCR adapter for scanned PDFs and single or merged image files."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Sequence

from PIL import Image, ImageFile, ImageOps, ImageSequence
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ImageFile.LOAD_TRUNCATED_IMAGES = True

from .converter import ConversionError, ConversionResult, _kill_process_tree
from .models import IssueCode
from .validation import IMAGE_EXTENSIONS, ensure_heif_support

SUPPORTED_OCR_LANGUAGES = {"vie", "eng", "vie+eng"}
DEFAULT_OCR_TIMEOUT_SECONDS = 600
_A4_PORTRAIT_PT = (595.28, 841.89)
_A4_LANDSCAPE_PT = (841.89, 595.28)
_A4_MARGIN_PT = 18.0
_MAX_SCAN_EDGE_PX = 2800
_MIN_SCAN_EDGE_PX = 1200
_MAX_UPSCALE_FACTOR = 2.5
_SAFE_MAX_IMAGE_PIXELS = 60_000_000
_MAX_TIFF_FRAMES = 50


def find_ocrmypdf() -> str | None:
    configured = os.environ.get("OFFICEFLOW_OCRMYPDF")
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    found = shutil.which("ocrmypdf") or shutil.which("ocrmypdf.exe")
    if found:
        return found
    candidates = [
        Path(sys.executable).with_name("ocrmypdf.exe"),
        Path(sys.executable).with_name("ocrmypdf"),
        Path(sys.prefix) / "Scripts" / "ocrmypdf.exe",
        Path(sys.prefix) / "bin" / "ocrmypdf",
        Path(__file__).resolve().parents[2] / ".venv" / "Scripts" / "ocrmypdf.exe",
        Path(__file__).resolve().parents[2] / ".venv" / "bin" / "ocrmypdf",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    return None


def find_tesseract() -> Path | None:
    configured = os.environ.get("OFFICEFLOW_TESSERACT")
    if configured and Path(configured).is_file():
        return Path(configured).resolve()
    found = shutil.which("tesseract") or shutil.which("tesseract.exe")
    if found:
        return Path(found).resolve()
    roots = {
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramW6432"),
        os.environ.get("ProgramFiles(x86)"),
        str(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs"),
    }
    roots.discard(None)
    for root in roots:
        candidate = Path(root) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.is_file():
            return candidate
    return None


def _has_traineddata(directory: Path) -> bool:
    try:
        return directory.is_dir() and any(directory.glob("*.traineddata"))
    except OSError:
        return False


def _has_tesseract_configs(directory: Path) -> bool:
    return (directory / "configs" / "hocr").is_file() and (directory / "pdf.ttf").is_file()


def _copy_missing_tesseract_support(source_tessdata: Path, target_tessdata: Path) -> None:
    target_tessdata.mkdir(parents=True, exist_ok=True)
    for subdir in ("configs", "tessconfigs"):
        src_sub = source_tessdata / subdir
        if src_sub.is_dir():
            shutil.copytree(src_sub, target_tessdata / subdir, dirs_exist_ok=True)
    for item in source_tessdata.iterdir():
        if item.is_file() and (
            item.name == "pdf.ttf"
            or item.suffix == ".traineddata"
            or item.name.startswith("eng.user-")
        ):
            dest = target_tessdata / item.name
            if not dest.is_file():
                shutil.copyfile(item, dest)


def _resolve_tessdata_dir(
    system_tessdata: Path | None,
    language: str = "vie",
    *,
    ensure_support: bool = True,
) -> Path | None:
    candidates: list[Path] = []
    for raw in (os.environ.get("OFFICEFLOW_TESSDATA"), os.environ.get("TESSDATA_PREFIX")):
        if not raw:
            continue
        base = Path(raw).expanduser()
        nested = base / "tessdata"
        if _has_traineddata(nested):
            candidates.append(nested)
        elif _has_traineddata(base):
            candidates.append(base)
    project_tessdata = Path(__file__).resolve().parents[2] / ".tesseract" / "tessdata"
    if _has_traineddata(project_tessdata):
        candidates.append(project_tessdata)
    if system_tessdata and _has_traineddata(system_tessdata):
        candidates.append(system_tessdata)
    if not candidates:
        return None

    requested_langs = [part.strip() for part in language.split("+") if part.strip()] or ["vie"]
    chosen = next(
        (
            c
            for c in candidates
            if all((c / f"{lang}.traineddata").is_file() for lang in requested_langs)
        ),
        next((c for c in candidates if (c / "vie.traineddata").is_file()), candidates[0]),
    )
    if (
        not ensure_support
        or (_has_tesseract_configs(chosen) and (chosen / "osd.traineddata").is_file())
        or system_tessdata is None
        or not system_tessdata.is_dir()
    ):
        return chosen

    try:
        _copy_missing_tesseract_support(system_tessdata, chosen)
        if _has_tesseract_configs(chosen):
            return chosen
    except OSError:
        pass

    fallback = Path(tempfile.gettempdir()) / "officeflow-tessdata"
    if fallback.is_symlink():
        return chosen
    try:
        _copy_missing_tesseract_support(system_tessdata, fallback)
        for cand in candidates:
            for trained in cand.glob("*.traineddata"):
                dest = fallback / trained.name
                if not dest.is_file():
                    shutil.copyfile(trained, dest)
        if _has_tesseract_configs(fallback):
            return fallback
    except OSError:
        pass
    return chosen


def _find_system_tessdata(tesseract_exe: Path | None) -> Path | None:
    """Locate system tessdata across Windows (next to tesseract.exe) and Linux/Debian/Alpine paths."""
    candidates: list[Path] = []
    if tesseract_exe is not None:
        candidates.append(tesseract_exe.parent / "tessdata")
    if os.name != "nt":
        candidates.extend(
            [
                Path("/usr/share/tesseract-ocr/5/tessdata"),
                Path("/usr/share/tesseract-ocr/4.00/tessdata"),
                Path("/usr/share/tesseract-ocr/tessdata"),
                Path("/usr/share/tessdata"),
                Path("/usr/local/share/tessdata"),
            ]
        )
    for cand in candidates:
        if _has_traineddata(cand):
            return cand
    return None


def inspect_tessdata(language: str = "vie") -> dict[str, Any]:
    """Read-only inspection of available Tesseract traineddata and support config files."""
    tesseract_exe = find_tesseract()
    system_tessdata = _find_system_tessdata(tesseract_exe)
    resolved = _resolve_tessdata_dir(system_tessdata, language, ensure_support=False)
    available_languages: list[str] = []
    support_ready = False
    if resolved is not None and resolved.is_dir():
        try:
            available_languages = sorted(
                {item.stem for item in resolved.glob("*.traineddata") if item.is_file()},
                key=str.casefold,
            )
            support_ready = _has_tesseract_configs(resolved)
        except OSError:
            pass
    lang_set = {lang.casefold() for lang in available_languages}
    return {
        "system_dir": str(system_tessdata) if system_tessdata else None,
        "resolved_dir": str(resolved) if resolved else None,
        "available_languages": available_languages,
        "required_languages": {
            "vie": "vie" in lang_set,
            "eng": "eng" in lang_set,
            "osd": "osd" in lang_set,
        },
        "support_files_ready": support_ready,
    }


def _build_ocr_env(language: str = "vie") -> dict[str, str]:
    env = os.environ.copy()
    tesseract_exe = find_tesseract()
    if tesseract_exe is not None:
        tesseract_dir = str(tesseract_exe.parent)
        path_entries = env.get("PATH", "").split(os.pathsep)
        if not any(os.path.normcase(entry) == os.path.normcase(tesseract_dir) for entry in path_entries):
            env["PATH"] = f"{tesseract_dir}{os.pathsep}{env.get('PATH', '')}"
    system_tessdata = _find_system_tessdata(tesseract_exe)
    tessdata_dir = _resolve_tessdata_dir(system_tessdata, language, ensure_support=True)
    if tessdata_dir is not None:
        env["TESSDATA_PREFIX"] = str(tessdata_dir)
    return env


def _tessdata_has_osd(env: dict[str, str]) -> bool:
    tess_dir = env.get("TESSDATA_PREFIX")
    if not tess_dir:
        return False
    base = Path(tess_dir)
    return (base / "osd.traineddata").is_file() or (base / "tessdata" / "osd.traineddata").is_file()


def _normalize_pil_frame(
    raw_frame: Image.Image,
    raw_dpi: Any,
    dest_png: Path,
) -> tuple[Path, bool, bool]:
    source_image = ImageOps.exif_transpose(raw_frame)
    source_image.load()

    if isinstance(raw_dpi, tuple) and len(raw_dpi) == 2:
        try:
            import math as _math

            dx, dy = float(raw_dpi[0]), float(raw_dpi[1])
            if _math.isfinite(dx) and _math.isfinite(dy) and dx > 10.0 and dy > 10.0:
                if abs(dx - dy) / max(dx, dy) > 0.05:
                    ratio = max(0.25, min(4.0, dx / dy))
                    new_h = max(1, int(round(source_image.height * ratio)))
                    if source_image.width * new_h <= _SAFE_MAX_IMAGE_PIXELS:
                        resized = source_image.resize((source_image.width, new_h), Image.Resampling.LANCZOS)
                        source_image.close()
                        source_image = resized
        except (TypeError, ValueError, ZeroDivisionError):
            pass

    if source_image.mode.startswith("I") or source_image.mode == "F":
        try:
            import numpy as np

            arr = np.asarray(source_image, dtype=np.float32)
            arr = np.nan_to_num(arr, nan=0.0, posinf=255.0, neginf=0.0)
            lo, hi = float(arr.min()), float(arr.max())
            if hi > lo:
                arr = (arr - lo) * (255.0 / (hi - lo))
            else:
                fill_val = 255.0 if lo > 0 else 0.0
                arr = np.full_like(arr, fill_val)
            normalized_image = Image.fromarray(arr.astype("uint8"), mode="L").convert("RGB")
        except Exception:
            try:
                gray = source_image.convert("I").point(lambda x: max(0, min(255, int(x / 256))))
                normalized_image = gray.convert("L").convert("RGB")
                gray.close()
            except Exception:
                normalized_image = source_image.convert("L").convert("RGB")
    elif "A" in source_image.getbands() or "transparency" in source_image.info:
        rgba = source_image.convert("RGBA")
        flattened = Image.new("RGB", rgba.size, "white")
        flattened.paste(rgba, mask=rgba.getchannel("A"))
        normalized_image = flattened
    elif source_image.mode == "RGB":
        normalized_image = source_image
    else:
        normalized_image = source_image.convert("RGB")

    w, h = normalized_image.size
    longest = max(w, h)
    if longest > _MAX_SCAN_EDGE_PX:
        scale = _MAX_SCAN_EDGE_PX / float(longest)
        new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
        normalized_image = normalized_image.resize(new_size, Image.Resampling.LANCZOS)
    elif longest < _MIN_SCAN_EDGE_PX and longest > 0:
        scale = min(_MAX_UPSCALE_FACTOR, 1800.0 / float(longest))
        if scale > 1.05:
            new_size = (max(1, int(round(w * scale))), max(1, int(round(h * scale))))
            normalized_image = normalized_image.resize(new_size, Image.Resampling.LANCZOS)

    sample_gray = normalized_image.convert("L").resize((64, 64))
    pixels_sorted = sorted(sample_gray.tobytes())
    sample_gray.close()
    p85 = pixels_sorted[int(len(pixels_sorted) * 0.85)]
    p50 = pixels_sorted[len(pixels_sorted) // 2]
    needs_adaptive = p50 < 235 or (p85 - p50) > 25

    is_landscape = normalized_image.width > normalized_image.height * 1.12
    normalized_image.save(dest_png, format="PNG", dpi=(300, 300))
    if normalized_image is not source_image:
        normalized_image.close()
    source_image.close()
    return dest_png, is_landscape, needs_adaptive


def _normalize_image_pages_to_pngs(
    source_path: Path, work_dir: Path, prefix: str = "page"
) -> list[tuple[Path, bool, bool]]:
    """Normalize single or multi-frame scan images (including HEIC & multi-page TIFF) into PNG pages."""
    if source_path.suffix.casefold() in {".heic", ".heif"}:
        if not ensure_heif_support():
            raise ConversionError(
                "Máy chủ chưa cài bộ giải mã HEIC/HEIF (pillow-heif). Hãy chuyển ảnh sang JPG/PNG trước khi tải lên.",
                IssueCode.UNSUPPORTED_TYPE,
            )
    results: list[tuple[Path, bool, bool]] = []
    try:
        with Image.open(source_path) as raw_image:
            base_dpi = raw_image.info.get("dpi")
            frames = ImageSequence.Iterator(raw_image)
            for idx, frame in enumerate(frames, start=1):
                if idx > _MAX_TIFF_FRAMES:
                    raise ConversionError(
                        f"Ảnh nhiều trang vượt quá giới hạn {_MAX_TIFF_FRAMES} trang mỗi tệp.",
                        IssueCode.UNREADABLE,
                    )
                if frame.width * frame.height > _SAFE_MAX_IMAGE_PIXELS:
                    raise ConversionError(
                        "Ảnh có độ phân giải quá lớn (> 60 megapixel). Hãy giảm kích thước ảnh trước khi OCR.",
                        IssueCode.UNREADABLE,
                    )
                frame_dpi = frame.info.get("dpi") or base_dpi
                dest_png = work_dir / f"{prefix}-f{idx:04d}.png"
                copied = frame.copy()
                try:
                    results.append(_normalize_pil_frame(copied, frame_dpi, dest_png))
                finally:
                    try:
                        copied.close()
                    except Exception:
                        pass
    except ConversionError:
        raise
    except (OSError, Image.DecompressionBombError, ValueError, SyntaxError, EOFError, AttributeError) as exc:
        raise ConversionError("Không đọc được ảnh scan.", IssueCode.UNREADABLE) from exc
    if not results:
        raise ConversionError("Không đọc được ảnh scan.", IssueCode.UNREADABLE)
    return results


def _normalize_image_to_png(source_path: Path, dest_png: Path) -> tuple[Path, bool, bool]:
    """Backwards-compatible single-frame helper."""
    pages = _normalize_image_pages_to_pngs(source_path, dest_png.parent, prefix=dest_png.stem)
    first_path, is_landscape, needs_adaptive = pages[0]
    if first_path != dest_png:
        first_path.replace(dest_png)
    return dest_png, is_landscape, needs_adaptive


def _images_to_clean_a4_pdf(items: Sequence[tuple[Path, bool]], dest_pdf: Path) -> Path:
    """Place each normalized image onto a uniform A4 Portrait/Landscape PDF page without distortion."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    img2pdf_mod: Any = None
    try:
        import img2pdf as _img2pdf

        img2pdf_mod = _img2pdf
    except Exception:
        img2pdf_mod = None

    with tempfile.TemporaryDirectory(
        prefix="a4pg-", dir=dest_pdf.parent, ignore_cleanup_errors=True
    ) as pg_tmp:
        pg_dir = Path(pg_tmp)
        for idx, (png_path, is_landscape) in enumerate(items, start=1):
            page_pdf = pg_dir / f"p-{idx:04d}.pdf"
            page_pt = _A4_LANDSCAPE_PT if is_landscape else _A4_PORTRAIT_PT
            built = False
            if img2pdf_mod is not None:
                try:
                    layout_fun = img2pdf_mod.get_layout_fun(
                        pagesize=page_pt,
                        border=(_A4_MARGIN_PT, _A4_MARGIN_PT),
                        fit=img2pdf_mod.FitMode.into,
                        auto_orient=False,
                    )
                    with page_pdf.open("wb") as out_stream:
                        img2pdf_mod.convert(str(png_path), layout_fun=layout_fun, outputstream=out_stream)
                    built = page_pdf.is_file() and page_pdf.stat().st_size > 0
                except Exception:
                    built = False

            if not built:
                # Pillow fallback: composite onto clean white A4 200-DPI canvas
                canvas_w = 2339 if is_landscape else 1654
                canvas_h = 1654 if is_landscape else 2339
                pad = 50
                with Image.open(png_path) as im:
                    rgb = im.convert("RGB")
                    canvas = Image.new("RGB", (canvas_w, canvas_h), "white")
                    try:
                        rgb.thumbnail((canvas_w - 2 * pad, canvas_h - 2 * pad), Image.Resampling.LANCZOS)
                        ox = (canvas_w - rgb.width) // 2
                        oy = (canvas_h - rgb.height) // 2
                        canvas.paste(rgb, (ox, oy))
                        canvas.save(page_pdf, "PDF", resolution=200.0)
                    finally:
                        canvas.close()
                        rgb.close()
            writer.append(str(page_pdf))

    with dest_pdf.open("wb") as out_handle:
        writer.write(out_handle)
    return dest_pdf


class OCRProcessor:
    """Create searchable PDFs locally using OCRmyPDF and Tesseract."""

    def __init__(
        self,
        executable: str | None = None,
        timeout_seconds: int = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> None:
        self.executable = executable or find_ocrmypdf()
        self.timeout_seconds = timeout_seconds
        if not self.executable:
            raise FileNotFoundError("Không tìm thấy OCRmyPDF trong môi trường Python hiện tại.")

    def _invoke_ocrmypdf(
        self,
        args: list[str],
        env: dict[str, str],
        *,
        cancel_event: threading.Event | None = None,
    ) -> tuple[int, str, str]:
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionError("Tác vụ OCR đã bị hủy theo yêu cầu.", IssueCode.OCR_FAILED)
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
            raise ConversionError(
                "Không khởi chạy được OCRmyPDF. Kiểm tra cài đặt OCRmyPDF/Tesseract.",
                IssueCode.OCR_FAILED,
            ) from exc

        deadline = time.monotonic() + float(self.timeout_seconds)
        stdout, stderr = "", ""
        while True:
            if cancel_event is not None and cancel_event.is_set():
                _kill_process_tree(proc)
                try:
                    proc.communicate(timeout=3)
                except Exception:
                    pass
                raise ConversionError("Tác vụ OCR đã bị hủy theo yêu cầu.", IssueCode.OCR_FAILED)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _kill_process_tree(proc)
                try:
                    proc.communicate(timeout=3)
                except Exception:
                    pass
                raise ConversionError(
                    f"OCR vượt quá {self.timeout_seconds} giây; hãy thử xử lý tệp ít trang hơn.",
                    IssueCode.OCR_FAILED,
                )
            try:
                stdout, stderr = proc.communicate(timeout=min(0.2, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
        return proc.returncode or 0, stdout or "", stderr or ""

    def _run_ocrmypdf(
        self,
        input_path: Path,
        output_path: Path,
        language: str,
        *,
        is_image_input: bool,
        enhance_scan: bool = False,
        adaptive_threshold: bool = False,
        cancel_event: threading.Event | None = None,
    ) -> ConversionResult:
        env = _build_ocr_env(language)
        base_args = [
            self.executable,
            "--output-type",
            "pdf",
            "--skip-text",
            "--jobs",
            "1",
            "-l",
            language,
        ]
        if is_image_input:
            base_args.extend(["--image-dpi", "300"])

        enhanced_args = list(base_args)
        if enhance_scan:
            enhanced_args.append("--deskew")
            if _tessdata_has_osd(env):
                enhanced_args.extend(["--rotate-pages", "--rotate-pages-threshold", "2.5"])
            if adaptive_threshold:
                enhanced_args.extend(["--tesseract-thresholding", "adaptive-otsu"])
            enhanced_args.append("--continue-on-soft-render-error")

        returncode, stdout, stderr = self._invoke_ocrmypdf(
            [*enhanced_args, str(input_path), str(output_path)],
            env,
            cancel_event=cancel_event,
        )

        # If enhanced scan flags (--deskew/--rotate-pages) fail on an unusual image/PDF,
        # retry cleanly with safe base OCRmyPDF flags before reporting an error.
        if (returncode != 0 or not output_path.is_file()) and enhance_scan:
            combined_first = f"{stderr}\n{stdout}".casefold()
            fatal_known = any(
                token in combined_first
                for token in (
                    "failed loading language",
                    "traineddata",
                    "language data",
                    "encrypted",
                    "password",
                    "digital signature",
                    "signed pdf",
                )
            )
            if not fatal_known:
                try:
                    output_path.unlink(missing_ok=True)
                except OSError:
                    pass
                returncode, stdout, stderr = self._invoke_ocrmypdf(
                    [*base_args, str(input_path), str(output_path)],
                    env,
                    cancel_event=cancel_event,
                )

        if returncode != 0 or not output_path.is_file():
            combined = f"{stderr}\n{stdout}".casefold()
            if (
                "failed loading language" in combined
                or "traineddata" in combined
                or "language data" in combined
            ):
                message = (
                    f"Thiếu gói ngôn ngữ OCR '{language}'. Cài gói Tesseract tương ứng rồi thử lại."
                )
            elif "encrypted" in combined or "password" in combined:
                message = "PDF được bảo vệ bằng mật khẩu; hãy lưu một bản PDF không khóa rồi thử lại."
                raise ConversionError(message, IssueCode.PASSWORD_PROTECTED)
            elif "digital signature" in combined or "signed pdf" in combined:
                message = "PDF có chữ ký số. OCR không thể giữ hiệu lực chữ ký; hãy dùng bản chưa ký."
                raise ConversionError(message, IssueCode.OCR_FAILED)
            else:
                message = (
                    "OCR không hoàn tất. Kiểm tra định dạng, ngôn ngữ Tesseract đã cài, "
                    "quyền truy cập và chất lượng scan."
                )
            raise ConversionError(message, IssueCode.OCR_FAILED)

        try:
            with output_path.open("rb") as pdf_file:
                if pdf_file.read(5) != b"%PDF-":
                    raise ConversionError("OCR tạo kết quả không phải PDF.", IssueCode.OCR_FAILED)
            reader = PdfReader(str(output_path), strict=False)
            if reader.is_encrypted:
                raise ConversionError("PDF kết quả đang bị khóa.", IssueCode.OCR_FAILED)
            page_count = len(reader.pages)
            if page_count < 1:
                raise ConversionError("PDF kết quả không có trang.", IssueCode.OCR_FAILED)
            text_length = sum(len((page.extract_text() or "").strip()) for page in reader.pages)
        except (OSError, PdfReadError, ValueError, TypeError) as exc:
            raise ConversionError("PDF tạo từ OCR không đọc được hoặc bị hỏng.", IssueCode.OCR_FAILED) from exc

        return ConversionResult(
            pdf_path=output_path,
            page_count=page_count,
            searchable_text_chars=text_length,
        )

    @staticmethod
    def _has_digital_signature(pdf_path: Path) -> bool:
        """Detect PDF digital signatures (/Sig / /ByteRange / SigFlags) across all pages & nested fields."""
        try:
            reader = PdfReader(str(pdf_path), strict=False)
            if reader.is_encrypted:
                return False

            def _field_has_sig(obj: Any, depth: int = 0) -> bool:
                if depth > 6:
                    return False
                if hasattr(obj, "get_object"):
                    obj = obj.get_object()
                if not isinstance(obj, dict):
                    return False
                if str(obj.get("/FT") or "") == "/Sig":
                    return True
                val = obj.get("/V")
                if hasattr(val, "get_object"):
                    val = val.get_object()
                if isinstance(val, dict) and (
                    str(val.get("/Type") or "") == "/Sig" or "/ByteRange" in val
                ):
                    return True
                kids = obj.get("/Kids") or []
                if hasattr(kids, "get_object"):
                    kids = kids.get_object()
                if isinstance(kids, list):
                    for kid in kids:
                        if _field_has_sig(kid, depth + 1):
                            return True
                return False

            root = reader.trailer.get("/Root")
            if hasattr(root, "get_object"):
                root = root.get_object()
            if isinstance(root, dict):
                acro = root.get("/AcroForm")
                if hasattr(acro, "get_object"):
                    acro = acro.get_object()
                if isinstance(acro, dict):
                    sig_flags = acro.get("/SigFlags")
                    if isinstance(sig_flags, int) and (sig_flags & 1):
                        return True
                    fields = acro.get("/Fields") or []
                    if hasattr(fields, "get_object"):
                        fields = fields.get_object()
                    for field_ref in fields if isinstance(fields, list) else []:
                        if _field_has_sig(field_ref):
                            return True
            for page in reader.pages:
                annots = page.get("/Annots") or []
                if hasattr(annots, "get_object"):
                    annots = annots.get_object()
                for a_ref in annots if isinstance(annots, list) else []:
                    a = a_ref.get_object() if hasattr(a_ref, "get_object") else a_ref
                    if isinstance(a, dict) and str(a.get("/FT") or "") == "/Sig":
                        return True
        except Exception:
            return False
        return False

    @staticmethod
    def _ensure_requested_languages_installed(language: str) -> None:
        """Fail fast before image normalization when resolved tessdata lacks a requested language pack."""
        info = inspect_tessdata(language)
        resolved = info.get("resolved_dir")
        if not resolved:
            return
        avail = {lang.casefold() for lang in (info.get("available_languages") or [])}
        missing = [part.strip() for part in language.split("+") if part.strip() and part.strip().casefold() not in avail]
        if missing:
            raise ConversionError(
                f"Thiếu gói ngôn ngữ OCR '{'+'.join(missing)}'. Cài gói Tesseract tương ứng rồi thử lại.",
                IssueCode.OCR_FAILED,
            )

    def process(
        self,
        source_path: Path,
        output_path: Path,
        language: str = "vie",
        *,
        cancel_event: threading.Event | None = None,
    ) -> ConversionResult:
        if language not in SUPPORTED_OCR_LANGUAGES:
            raise ValueError("Ngôn ngữ OCR không được hỗ trợ.")
        extension = source_path.suffix.casefold()
        if extension != ".pdf" and extension not in IMAGE_EXTENSIONS:
            raise ConversionError("OCR chỉ nhận PDF hoặc ảnh scan.", IssueCode.UNSUPPORTED_TYPE)
        if extension == ".pdf" and self._has_digital_signature(source_path):
            raise ConversionError(
                "PDF có chữ ký số. Thêm lớp chữ OCR sẽ làm mất hiệu lực chữ ký số nên hệ thống từ chối sửa tệp này.",
                IssueCode.OCR_FAILED,
            )
        self._ensure_requested_languages_installed(language)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if extension in IMAGE_EXTENSIONS:
            with tempfile.TemporaryDirectory(
                prefix="scan-", dir=output_path.parent, ignore_cleanup_errors=True
            ) as work_str:
                work_dir = Path(work_str)
                pages = _normalize_image_pages_to_pngs(source_path, work_dir, prefix="p")
                any_adaptive = any(ad for _, _, ad in pages)
                a4_pdf = _images_to_clean_a4_pdf(
                    [(p, land) for p, land, _ in pages], work_dir / "scan-a4.pdf"
                )
                return self._run_ocrmypdf(
                    a4_pdf,
                    output_path,
                    language,
                    is_image_input=False,
                    enhance_scan=True,
                    adaptive_threshold=any_adaptive,
                    cancel_event=cancel_event,
                )
        return self._run_ocrmypdf(
            source_path,
            output_path,
            language,
            is_image_input=False,
            enhance_scan=True,
            cancel_event=cancel_event,
        )

    def merge_images_to_pdf(
        self,
        image_paths: Sequence[Path],
        output_path: Path,
        language: str = "vie",
        *,
        cancel_event: threading.Event | None = None,
    ) -> ConversionResult:
        """Combine one or more scan images (including multi-page TIFF & HEIC) into one clean A4 searchable PDF."""
        if language not in SUPPORTED_OCR_LANGUAGES:
            raise ValueError("Ngôn ngữ OCR không được hỗ trợ.")
        if not image_paths:
            raise ValueError("Cần ít nhất một ảnh để ghép PDF.")
        for path in image_paths:
            if path.suffix.casefold() not in IMAGE_EXTENSIONS:
                raise ConversionError("OCR ghép ảnh chỉ nhận các định dạng ảnh scan.", IssueCode.UNSUPPORTED_TYPE)

        self._ensure_requested_languages_installed(language)
        if len(image_paths) == 1:
            return self.process(image_paths[0], output_path, language, cancel_event=cancel_event)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="merge-", dir=output_path.parent, ignore_cleanup_errors=True
        ) as work_str:
            work_dir = Path(work_str)
            normalized_items: list[tuple[Path, bool]] = []
            any_adaptive = False
            for index, path in enumerate(image_paths, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    raise ConversionError("Tác vụ OCR đã bị hủy theo yêu cầu.", IssueCode.OCR_FAILED)
                pages = _normalize_image_pages_to_pngs(path, work_dir, prefix=f"img-{index:04d}")
                for png_path, is_landscape, needs_adaptive in pages:
                    normalized_items.append((png_path, is_landscape))
                    any_adaptive = any_adaptive or needs_adaptive

            raw_merged_pdf = _images_to_clean_a4_pdf(normalized_items, work_dir / "merged-a4.pdf")
            return self._run_ocrmypdf(
                raw_merged_pdf,
                output_path,
                language,
                is_image_input=False,
                enhance_scan=True,
                adaptive_threshold=any_adaptive,
                cancel_event=cancel_event,
            )
