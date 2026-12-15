"""Zero-config public HTTPS Cloudflare Quick Tunnel launcher for AutoSuite."""

from __future__ import annotations

import atexit
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.request

PORT = 8501
_TRYCLOUDFLARE_RE = re.compile(r"https://([a-z0-9-]+\.trycloudflare\.com)", re.IGNORECASE)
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

    cmd = [
        str(cf_exe),
        "tunnel",
        "--url",
        f"http://127.0.0.1:{PORT}",
        "--no-autoupdate",
    ]
    print("Đang mở đường hầm HTTPS công khai (Cloudflare Tunnel)...", flush=True)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    announced = False
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            m = _TRYCLOUDFLARE_RE.search(line)
            if m and not announced:
                host = m.group(1).lower()
                url = f"https://{host}"
                _tunnel_host_file().write_text(host, encoding="utf-8")
                _tunnel_url_file().write_text(url, encoding="utf-8")
                announced = True
                print("", flush=True)
                print("=" * 68, flush=True)
                print(f"  LINK CÔNG KHAI AUTOSUITE: {url}", flush=True)
                print("  Gửi link này cho bạn cùng nhóm mở trực tiếp (đầy đủ Word/OCR/AI)!", flush=True)
                print("  Giữ cửa sổ này mở khi đang dùng — đóng cửa sổ để tắt link.", flush=True)
                print("=" * 68, flush=True)
                print("", flush=True)
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 0
    finally:
        _clear_tunnel_files()


if __name__ == "__main__":
    raise SystemExit(main())
