"""Zero-config public HTTPS Cloudflare Quick Tunnel launcher for AutoSuite."""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request

PORT = 8501
_TRYCLOUDFLARE_RE = re.compile(r"https://([a-z0-9-]+\.trycloudflare\.com)(?![a-z0-9.-])", re.IGNORECASE)
_RESERVED_TRYCLOUDFLARE_HOSTS = frozenset({
    "api.trycloudflare.com",
    "www.trycloudflare.com",
    "status.trycloudflare.com",
})


def _extract_public_trycloudflare_host(line: str) -> str | None:
    """Return a valid Quick Tunnel hostname from a cloudflared output line, ignoring API/error URLs."""
    for m in _TRYCLOUDFLARE_RE.finditer(line):
        host = m.group(1).lower()
        if host in _RESERVED_TRYCLOUDFLARE_HOSTS:
            continue
        sub = host.removesuffix(".trycloudflare.com")
        if "-" not in sub or len(sub) < 6:
            continue
        return host
    return None
_DOWNLOAD_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"


def _state_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    d = base / "OfficeFlow"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _tunnel_host_file() -> Path:
    return _state_dir() / "tunnel-host.txt"


def _tunnel_url_file() -> Path:
    return _state_dir() / "tunnel-url.txt"


def _clear_tunnel_files() -> None:
    for p in (_tunnel_host_file(), _tunnel_url_file()):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _find_or_download_cloudflared(project_root: Path) -> Path:
    found = shutil.which("cloudflared")
    if found:
        return Path(found)
    local_bin = project_root / ".tools" / "cloudflared" / "cloudflared.exe"
    if local_bin.is_file() and local_bin.stat().st_size > 1_000_000:
        return local_bin
    local_bin.parent.mkdir(parents=True, exist_ok=True)
    print("Đang tải cloudflared chính chủ từ Cloudflare (chỉ tải 1 lần)...", flush=True)
    urllib.request.urlretrieve(_DOWNLOAD_URL, str(local_bin))
    return local_bin


def _ensure_local_server() -> None:
    from .daemon_24x7 import _is_healthy, spawn_detached

    if not _is_healthy():
        print("Đang khởi động máy chủ AutoSuite cục bộ (127.0.0.1:8501)...", flush=True)
        spawn_detached()


def main() -> int:
    project_root = Path(__file__).resolve().parents[2]
    _ensure_local_server()
    cf_exe = _find_or_download_cloudflared(project_root)

    atexit.register(_clear_tunnel_files)
    _clear_tunnel_files()

    named_token = (
        os.environ.get("OFFICEFLOW_CLOUDFLARE_TOKEN")
        or os.environ.get("CLOUDFLARE_TUNNEL_TOKEN")
        or ""
    ).strip()
    custom_host = (os.environ.get("OFFICEFLOW_TUNNEL_HOSTNAME") or "").strip().lower()

    if named_token:
        cmd = [str(cf_exe), "tunnel", "--no-autoupdate", "run", "--token", named_token]
        if custom_host:
            _tunnel_host_file().write_text(custom_host, encoding="utf-8")
            _tunnel_url_file().write_text(f"https://{custom_host}", encoding="utf-8")
        print("Đang khởi chạy Cloudflare Named Tunnel (tên miền cố định)...", flush=True)
    else:
        cmd = [
            str(cf_exe),
            "tunnel",
            "--url",
            f"http://127.0.0.1:{PORT}",
            "--no-autoupdate",
        ]
        print("Đang mở đường hầm HTTPS công khai (Cloudflare Tunnel)...", flush=True)

    backoff = 3.0
    try:
        while True:
            _ensure_local_server()
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            announced = False
            last_error = ""
            started_at = time.monotonic()
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    stripped = line.strip()
                    if stripped and (
                        "ERR " in stripped
                        or "failed to " in stripped.lower()
                        or "error" in stripped.lower()
                    ):
                        last_error = stripped
                    if not named_token:
                        host = _extract_public_trycloudflare_host(line)
                        if host and not announced:
                            url = f"https://{host}"
                            _tunnel_host_file().write_text(host, encoding="utf-8")
                            _tunnel_url_file().write_text(url, encoding="utf-8")
                            announced = True
                            print("", flush=True)
                            print("=" * 68, flush=True)
                            print(f"  LINK CÔNG KHAI AUTOSUITE: {url}", flush=True)
                            print("  Gửi link này cho bạn cùng nhóm mở trực tiếp (đầy đủ Word/OCR/AI)!", flush=True)
                            print("  Tự động nối lại nếu rớt mạng — đóng cửa sổ để tắt link.", flush=True)
                            print("=" * 68, flush=True)
                            print("", flush=True)
                rc = proc.wait()
            except KeyboardInterrupt:
                proc.terminate()
                return 0
            finally:
                if not named_token:
                    _clear_tunnel_files()

            # Reset backoff if tunnel stayed alive for > 60s
            if (time.monotonic() - started_at) > 60.0:
                backoff = 3.0
            if last_error:
                print(f"Chi tiết lỗi Cloudflare: {last_error}", flush=True)
            print(
                f"Đường hầm Cloudflare vừa ngắt (mã {rc}). Tự động nối lại sau {int(backoff)} giây...",
                flush=True,
            )
            time.sleep(backoff)
            backoff = min(15.0, backoff * 1.5)
    finally:
        _clear_tunnel_files()


if __name__ == "__main__":
    raise SystemExit(main())
