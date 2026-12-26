"""Ultra-lightweight Starlette + Uvicorn web backend for AutoSuite (< 45 MB idle RAM).

Design principles:
- Lazy-import heavy conversion/PDF modules inside worker threads so idle server boot stays ~30 MB RSS.
- Stream multipart uploads in 64 KB chunks directly to isolated temp staging (never buffer full files in RAM).
- Stream downloads via native HTTP FileResponse (`Content-Disposition: attachment` + `Accept-Ranges: bytes`)
  so browsers trigger their native top-right Download bar at 0 ms latency and 0 MB JS heap, identical to
  top-tier MP4/MP3/video downloaders and document converters (Cobalt, Y2Mate, iLovePDF, Convertio).
- Never scan, query, or expose server-side host user directories (`C:\\Users\\...`).
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import ctypes
from dataclasses import dataclass, field
import gc
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, AsyncIterator, Literal
import unicodedata
import urllib.parse
import zipfile

from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).with_name("static")
_HEX_ID_RE = re.compile(r"^[a-f0-9]{32}$")

_MAX_FILES = 20
_MAX_SINGLE_BYTES = 100 * 1024 * 1024
_MAX_BATCH_BYTES = 500 * 1024 * 1024
_MAX_MULTIPART_OVERHEAD = 4 * 1024 * 1024

_DEFAULT_LOCAL_HOSTS = frozenset(
    {"127.0.0.1", "localhost", "autosuite.localhost", "::1", "[::1]"}
)

_MIME_PDF = "application/pdf"
_MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MIME_PNG = "image/png"
_MIME_JPEG = "image/jpeg"


def _trim_process_memory() -> None:
    """Run Python GC and return unused heap pages to the OS where supported."""
    gc.collect()
    if os.name == "nt":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetProcessWorkingSetSize(
                handle, ctypes.c_size_t(-1), ctypes.c_size_t(-1)
            )
        except Exception:
            pass
    else:
        try:
            libc = ctypes.CDLL("libc.so.6")
            libc.malloc_trim(0)
        except Exception:
            pass


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def build_content_disposition(
    disposition: Literal["attachment", "inline"], filename: str
) -> str:
    """Build RFC 6266 + RFC 5987 dual Content-Disposition header for Vietnamese UTF-8 names."""
    clean_utf8 = (
        (filename or "tai-lieu.pdf")
        .replace("\r", "")
        .replace("\n", "")
        .replace("\x00", "")
        .strip()
    )
    ascii_fallback = (
        unicodedata.normalize("NFKD", clean_utf8)
        .encode("ascii", "ignore")
        .decode("ascii")
        .replace('"', "")
        .replace("\\", "_")
        .replace(";", "_")
        .strip()
    )
    if not ascii_fallback or ascii_fallback.startswith("."):
        ext = Path(clean_utf8).suffix or ".pdf"
        ascii_fallback = f"autosuite-file{ext}"
    quoted_utf8 = urllib.parse.quote(clean_utf8, safe="-_.~")
    return f'{disposition}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quoted_utf8}'


_TUNNEL_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{2,120}$")


def _active_tunnel_host() -> str:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    host_file = base / "OfficeFlow" / "tunnel-host.txt"
    try:
        raw = host_file.read_text(encoding="utf-8").strip().lower()
        if raw and _TUNNEL_HOST_RE.match(raw):
            return raw
    except OSError:
        pass
    return ""


def _allowed_hosts() -> set[str]:
    raw = os.environ.get("OFFICEFLOW_ALLOWED_HOSTS", "").strip()
    if raw == "*":
        return {"*"}
    extra = {item.strip().lower() for item in raw.split(",") if item.strip()}
    tunnel_host = _active_tunnel_host()
    if tunnel_host:
        extra.add(tunnel_host)
    return set(_DEFAULT_LOCAL_HOSTS) | extra


def _normalize_netloc(netloc: str, scheme: str = "") -> str:
    value = (netloc or "").strip().lower()
    if scheme == "https" and value.endswith(":443"):
        return value[:-4]
    if scheme == "http" and value.endswith(":80"):
        return value[:-3]
    return value


def _extract_hostname(netloc: str) -> str:
    value = (netloc or "").strip().lower()
    if not value or "@" in value or any(ch.isspace() for ch in value):
        return ""
    if value.startswith("["):
        end = value.find("]")
        return value[: end + 1] if end != -1 else ""
    return value.split(":", 1)[0]


def _allowed_cors_origins() -> set[str]:
    raw = os.environ.get("OFFICEFLOW_CORS_ORIGINS", "").strip()
    if not raw:
        return set()
    return {item.strip().rstrip("/").lower() for item in raw.split(",") if item.strip()}


_CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self' https://static.cloudflareinsights.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "connect-src 'self' https://cloudflareinsights.com; "
    "frame-src 'self' blob:; "
    "object-src 'self' blob:; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)


def _apply_security_headers(response: Response, request: Request) -> Response:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    )
    response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
    if _is_https_request(request):
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


class _BodyTooLargeError(BaseException):
    """Raised by BodySizeLimitMiddleware when streamed request bytes exceed endpoint cap."""


def _contains_body_too_large(exc: BaseException) -> bool:
    if isinstance(exc, _BodyTooLargeError):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_contains_body_too_large(sub) for sub in exc.exceptions)
    return False


class BodySizeLimitMiddleware:
    """Pure-ASGI streaming body-size limiter protecting against chunked/JSON OOM DoS."""

    def __init__(self, app_inner: Any) -> None:
        self.app = app_inner

    @staticmethod
    def _limit_for_request(method: str, path: str) -> int | None:
        if method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        if path == "/api/jobs":
            return _MAX_BATCH_BYTES + 20 * 1024 * 1024  # 520 MB
        if path == "/api/pdf/thumbnails":
            return 42 * 1024 * 1024
        if path == "/api/chat/upload":
            return 22 * 1024 * 1024
        if path.startswith("/api/"):
            return 256 * 1024  # 256 KB cap for JSON API endpoints
        return 1024 * 1024

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method") or "GET").upper()
        path = str(scope.get("path") or "")
        limit = self._limit_for_request(method, path)
        if limit is None:
            await self.app(scope, receive, send)
            return

        for k, v in scope.get("headers") or ():
            if k.lower() == b"content-length":
                try:
                    if int(v.decode("latin-1").strip()) > limit:
                        resp = JSONResponse(
                            {"error": "Dung lượng yêu cầu vượt quá giới hạn cho phép."},
                            status_code=413,
                        )
                        await resp(scope, receive, send)
                        return
                except ValueError:
                    pass
                break

        # For small JSON/form endpoints (<= 1 MB), read & cap upfront before TaskGroup middlewares
        if limit <= 1024 * 1024:
            chunks: list[bytes] = []
            total = 0
            while True:
                msg = await receive()
                mtype = msg.get("type")
                if mtype == "http.disconnect":
                    return
                if mtype == "http.request":
                    part = msg.get("body") or b""
                    total += len(part)
                    if total > limit:
                        resp = JSONResponse(
                            {"error": "Dung lượng yêu cầu vượt quá giới hạn cho phép."},
                            status_code=413,
                        )
                        await resp(scope, receive, send)
                        return
                    if part:
                        chunks.append(part)
                    if not msg.get("more_body", False):
                        break
            buffered = b"".join(chunks)
            replayed = False

            async def _replay_receive() -> dict[str, Any]:
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": buffered, "more_body": False}
                return await receive()

            await self.app(scope, _replay_receive, send)
            return

        received = 0
        response_started = False

        async def _limited_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                body = message.get("body") or b""
                received += len(body)
                if received > limit:
                    raise _BodyTooLargeError()
            return message

        async def _tracking_send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, _limited_receive, _tracking_send)
        except BaseException as exc:
            if _contains_body_too_large(exc):
                if not response_started:
                    resp = JSONResponse(
                        {"error": "Dung lượng yêu cầu vượt quá giới hạn cho phép."},
                        status_code=413,
                    )
                    await resp(scope, receive, send)
                return
            raise


class LocalOriginMiddleware(BaseHTTPMiddleware):
    """Protect local AutoSuite server against DNS rebinding and cross-site CSRF."""

    async def dispatch(self, request: Request, call_next):
        allowed = _allowed_hosts()
        host_header = request.headers.get("host", "").strip()
        req_hostname = _extract_hostname(host_header)

        if "*" not in allowed and req_hostname not in allowed:
            return _apply_security_headers(
                JSONResponse(
                    {"error": "Truy cập bị từ chối: Host không hợp lệ."}, status_code=403
                ),
                request,
            )

        cors_origins = _allowed_cors_origins()
        origin = request.headers.get("origin", "").strip()
        origin_norm = origin.rstrip("/").lower()
        cors_trusted = bool(origin_norm and origin_norm in cors_origins)

        if request.method == "OPTIONS" and cors_trusted:
            return _apply_security_headers(
                Response(
                    status_code=204,
                    headers={
                        "Access-Control-Allow-Origin": origin,
                        "Access-Control-Allow-Methods": "GET, POST, PATCH, DELETE, OPTIONS",
                        "Access-Control-Allow-Headers": "Content-Type, Accept",
                        "Access-Control-Allow-Credentials": "true",
                        "Vary": "Origin",
                    },
                ),
                request,
            )

        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not cors_trusted:
            sec_site = request.headers.get("sec-fetch-site", "").strip().lower()
            if sec_site == "cross-site":
                return _apply_security_headers(
                    JSONResponse(
                        {"error": "Truy cập chéo trang (CSRF) bị từ chối."}, status_code=403
                    ),
                    request,
                )
            if origin:
                if origin.lower() == "null":
                    return _apply_security_headers(
                        JSONResponse({"error": "Origin không hợp lệ."}, status_code=403),
                        request,
                    )
                parsed = urllib.parse.urlsplit(origin)
                origin_host = _extract_hostname(parsed.netloc)
                if parsed.scheme not in {"http", "https"} or not origin_host:
                    return _apply_security_headers(
                        JSONResponse({"error": "Origin không hợp lệ."}, status_code=403),
                        request,
                    )
                if _normalize_netloc(parsed.netloc, parsed.scheme) != _normalize_netloc(
                    host_header, parsed.scheme
                ):
                    return _apply_security_headers(
                        JSONResponse(
                            {"error": "Origin không khớp với Host."}, status_code=403
                        ),
                        request,
                    )
                if "*" not in allowed and origin_host not in allowed:
                    return _apply_security_headers(
                        JSONResponse(
                            {"error": "Origin không nằm trong danh sách tin cậy."},
                            status_code=403,
                        ),
                        request,
                    )

        response = await call_next(request)
        if cors_trusted:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Vary"] = "Origin"
        return _apply_security_headers(response, request)


_auth_service: Any = None
_auth_service_lock = threading.Lock()


def _get_auth_service():
    global _auth_service
    if _auth_service is None:
        with _auth_service_lock:
            if _auth_service is None:
                from .auth import AuthService

                _auth_service = AuthService()
    return _auth_service


def _is_https_request(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    peer = (request.client.host if request.client else "").strip()
    if _is_trusted_proxy_peer(peer):
        proto = request.headers.get("x-forwarded-proto", "").strip().lower()
        return proto == "https"
    return False


def _set_auth_cookie(response: Response, request: Request, token: str, max_age: int) -> None:
    from .auth import COOKIE_NAME

    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=max_age,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )


def _clear_auth_cookie(response: Response, request: Request) -> None:
    from .auth import COOKIE_NAME

    response.delete_cookie(
        key=COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
    )


class AuthCookieMiddleware(BaseHTTPMiddleware):
    """Cookie-based Authentication & Sliding Expiration middleware."""

    async def dispatch(self, request: Request, call_next):
        request.state.user = None
        refreshed: tuple[str, int] | None = None
        cookie_val = request.cookies.get("autosuite_session")
        if cookie_val:
            auth_svc = _get_auth_service()
            user, refreshed = await run_in_threadpool(auth_svc.authenticate_cookie, cookie_val)
            request.state.user = user

        response = await call_next(request)
        if refreshed is not None and "set-cookie" not in {k.lower() for k in response.headers.keys()}:
            token, max_age = refreshed
            _set_auth_cookie(response, request, token, max_age)
        return response


@dataclass(slots=True)
class JobRecord:
    job: Any  # officeflow.models.BatchJob
    created_mono: float
    last_accessed: float
    user_id: int | None = None
    started_mono: float = 0.0
    finished_mono: float = 0.0
    status: str = "queued"  # queued | converting | review | failed | cancelled
    cancelled: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event)
    progress_completed: int = 0
    progress_total: int = 0
    progress_current_file: str = ""
    error_message: str | None = None
    selected_ids: set[str] = field(default_factory=set)
    edited_names: dict[str, str] = field(default_factory=dict)
    ai_provider: str = ""
    ai_model: str = ""
    ai_filter_request: str = ""
    ai_suggestions: dict[str, Any] = field(default_factory=dict)
    ai_errors: dict[str, str] = field(default_factory=dict)
    doc_pages_cache: dict[str, list[Any]] = field(default_factory=dict)
    worker_active: bool = False
    in_use: int = 0
    version: int = 1
    lock: threading.Lock = field(default_factory=threading.Lock)


class BoundedJobStore:
    """LRU + TTL bounded job store that cleans staging directories immediately on eviction."""

    def __init__(self, max_jobs: int = 8, ttl_seconds: float = 1800.0) -> None:
        self.max_jobs = max_jobs
        self.ttl_seconds = ttl_seconds
        self._jobs: OrderedDict[str, JobRecord] = OrderedDict()
        self._lock = threading.RLock()

    @staticmethod
    def _is_protected(rec: JobRecord) -> bool:
        return rec.worker_active or rec.in_use > 0 or rec.status in {"queued", "converting"}

    def peek(self, job_id: str) -> JobRecord | None:
        if not _HEX_ID_RE.match(job_id or ""):
            return None
        with self._lock:
            return self._jobs.get(job_id)

    def touch(self, job_id: str) -> JobRecord | None:
        if not _HEX_ID_RE.match(job_id or ""):
            return None
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return None
            with record.lock:
                record.last_accessed = time.monotonic()
            self._jobs.move_to_end(job_id)
            return record

    def get(self, job_id: str) -> JobRecord | None:
        return self.touch(job_id)

    def acquire_lease(self, record: JobRecord) -> bool:
        """Atomically pin a job against eviction/deletion while serving downloads, previews, or AI."""
        with self._lock:
            jid = record.job.batch_id
            if self._jobs.get(jid) is not record:
                return False
            with record.lock:
                if record.cancelled or record.job.staging_dir is None:
                    return False
                record.in_use += 1
                record.last_accessed = time.monotonic()
            self._jobs.move_to_end(jid)
            return True

    def release_lease(self, record: JobRecord) -> None:
        """Release an active reader lease and finalize deferred cancellation if waiting."""
        to_evict: JobRecord | None = None
        with self._lock:
            with record.lock:
                record.in_use = max(0, record.in_use - 1)
                should_evict = (
                    record.in_use == 0
                    and not record.worker_active
                    and record.cancelled
                )
            if should_evict:
                to_evict = self._jobs.pop(record.job.batch_id, None)
        if to_evict is not None:
            self._finalize_eviction([to_evict])

    def put(self, record: JobRecord) -> bool:
        evicted: list[JobRecord] = []
        now = time.monotonic()
        with self._lock:
            for jid, rec in list(self._jobs.items()):
                with rec.lock:
                    can_evict = (
                        not self._is_protected(rec)
                        and (now - rec.last_accessed) > self.ttl_seconds
                    )
                if can_evict:
                    evicted.append(self._jobs.pop(jid))

            while len(self._jobs) >= self.max_jobs:
                victim_id = None
                for jid, rec in self._jobs.items():
                    with rec.lock:
                        if not self._is_protected(rec):
                            victim_id = jid
                            break
                if victim_id is None:
                    break
                evicted.append(self._jobs.pop(victim_id))

            if len(self._jobs) >= self.max_jobs:
                accepted = False
            else:
                self._jobs[record.job.batch_id] = record
                accepted = True

        if evicted:
            self._finalize_eviction(evicted)
        return accepted

    def pop(self, job_id: str) -> JobRecord | None:
        if not _HEX_ID_RE.match(job_id or ""):
            return None
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return None
            with record.lock:
                if record.worker_active or record.in_use > 0:
                    return None
            self._jobs.pop(job_id, None)
        self._finalize_eviction([record])
        return record

    def cancel_or_pop(self, job_id: str) -> bool:
        """Immediately remove finished jobs; defer staging deletion for active workers."""
        if not _HEX_ID_RE.match(job_id or ""):
            return False
        record_to_evict: JobRecord | None = None
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return False
            with record.lock:
                if self._is_protected(record):
                    record.cancelled = True
                    record.cancel_event.set()
                    if record.status in {"queued", "converting"}:
                        record.status = "cancelled"
                    record.version += 1
                    return True
            record.cancel_event.set()
            record_to_evict = self._jobs.pop(job_id, None)
        if record_to_evict is not None:
            self._finalize_eviction([record_to_evict])
        return True

    def evict_expired(self) -> int:
        now = time.monotonic()
        evicted: list[JobRecord] = []
        active_ids: set[str] = set()
        with self._lock:
            for jid, rec in list(self._jobs.items()):
                with rec.lock:
                    can_evict = (
                        not self._is_protected(rec)
                        and (now - rec.last_accessed) > self.ttl_seconds
                    )
                if can_evict:
                    evicted.append(self._jobs.pop(jid))
                else:
                    active_ids.add(jid)
        if evicted:
            self._finalize_eviction(evicted)
        # Periodically sweep orphan staging folders older than 2 hours on 24/7 VPS
        last_sweep = getattr(self, "_last_orphan_sweep", 0.0)
        if (now - last_sweep) >= 1800.0:
            self._last_orphan_sweep = now
            try:
                from .staging import cleanup_orphaned_staging

                cleanup_orphaned_staging(max_age_hours=2.0, active_batch_ids=active_ids)
            except Exception:
                pass
        return len(evicted)

    def clear_all(self) -> None:
        with self._lock:
            all_records = list(self._jobs.values())
            self._jobs.clear()
        if all_records:
            self._finalize_eviction(all_records)

    @staticmethod
    def _finalize_eviction(records: list[JobRecord]) -> None:
        from .staging import cleanup_batch_staging

        for rec in records:
            try:
                with rec.lock:
                    staging_dir = rec.job.staging_dir
                    rec.job.staging_dir = None
                    rec.job.pdf_password = ""
                    rec.job.signature_data = ""
                    rec.job.outputs.clear()
                    rec.job.sources.clear()
                    rec.ai_suggestions.clear()
                    rec.doc_pages_cache.clear()
                cleanup_batch_staging(staging_dir)
            except Exception:
                pass
        _trim_process_memory()


def _default_max_jobs() -> int:
    try:
        return max(8, min(128, int(os.environ.get("OFFICEFLOW_MAX_JOBS", "32"))))
    except ValueError:
        return 32


_store = BoundedJobStore(max_jobs=_default_max_jobs(), ttl_seconds=1800.0)
_heavy_sem_default = 1 if os.name != "nt" else 2
try:
    _heavy_concurrency = max(1, min(4, int(os.environ.get("OFFICEFLOW_HEAVY_CONCURRENCY", str(_heavy_sem_default)))))
except ValueError:
    _heavy_concurrency = _heavy_sem_default
_HEAVY_SEM = threading.Semaphore(_heavy_concurrency)
_convert_executor: ThreadPoolExecutor | None = None
_ai_executor: ThreadPoolExecutor | None = None
_chat_executor: ThreadPoolExecutor | None = None
_executor_lock = threading.Lock()
_chat_limiter: Any = None
_register_limiter: Any = None
_upload_limiter: Any = None
_otp_limiter: Any = None
_chat_limiter_lock = threading.Lock()


class _EphemeralChatDocStore:
    """Bounded in-memory store for files attached directly to the floating AI chatbot."""

    def __init__(self, max_items: int = 16, ttl_seconds: float = 1800.0) -> None:
        self.max_items = max_items
        self.ttl_seconds = ttl_seconds
        self._items: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, doc_name: str, pages: list[Any], owner_id: int | None) -> str:
        import secrets

        doc_id = secrets.token_hex(16)
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            self._items[doc_id] = {
                "doc_name": doc_name,
                "pages": pages,
                "owner_id": owner_id,
                "last_accessed": now,
            }
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)
        return doc_id

    def get(self, doc_id: str, owner_id: int | None) -> dict[str, Any] | None:
        if not _HEX_ID_RE.match(doc_id or ""):
            return None
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            item = self._items.get(doc_id)
            if item is None:
                return None
            if item["owner_id"] is not None and item["owner_id"] != owner_id:
                return None
            item["last_accessed"] = now
            self._items.move_to_end(doc_id)
            return item

    def prune_expired(self) -> int:
        now = time.monotonic()
        with self._lock:
            before = len(self._items)
            self._prune(now)
            return before - len(self._items)

    def _prune(self, now: float) -> None:
        for k, v in list(self._items.items()):
            if (now - v["last_accessed"]) > self.ttl_seconds:
                self._items.pop(k, None)


_chat_doc_store = _EphemeralChatDocStore()


_TRUSTED_PROXY_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
)


def _is_trusted_proxy_peer(peer: str) -> bool:
    """Trust loopback and RFC-1918 private reverse-proxy hops (e.g. EXP Cloud 10.250.x.x)."""
    if not peer:
        return False
    if peer in {"127.0.0.1", "::1", "localhost"}:
        return True
    try:
        ip = ipaddress.ip_address(peer)
        return any(ip in net for net in _TRUSTED_PROXY_NETS)
    except ValueError:
        return False


def _get_client_ip(request: Request) -> str:
    """Resolve real client IP behind Cloudflare Tunnel / private reverse proxy safely."""
    peer = (request.client.host if request.client else "").strip()
    if _is_trusted_proxy_peer(peer):
        cf_ip = request.headers.get("cf-connecting-ip", "").strip()
        if cf_ip and len(cf_ip) <= 64:
            return cf_ip
        xff = request.headers.get("x-forwarded-for", "").strip()
        if xff:
            # Parse right-to-left to defeat client-spoofed leftmost X-Forwarded-For values
            hops = [part.strip() for part in xff.split(",") if part.strip()]
            for hop in reversed(hops):
                if len(hop) <= 64 and not _is_trusted_proxy_peer(hop):
                    return hop
    return peer or "local"


def _process_rss_mb() -> float:
    try:
        if os.name == "nt":
            class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(
                handle, ctypes.byref(counters), counters.cb
            ):
                return round(counters.WorkingSetSize / (1024 * 1024), 1)
        else:
            # Prefer live VmRSS from /proc/self/status on Linux over lifetime peak ru_maxrss
            status_path = Path("/proc/self/status")
            if status_path.is_file():
                for line in status_path.read_text(encoding="ascii", errors="ignore").splitlines():
                    if line.startswith("VmRSS:"):
                        parts = line.split()
                        if len(parts) >= 2 and parts[1].isdigit():
                            return round(int(parts[1]) / 1024.0, 1)
            import resource

            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    except Exception:
        pass
    return 0.0


def _get_chat_limiter():
    global _chat_limiter
    if _chat_limiter is None:
        with _chat_limiter_lock:
            if _chat_limiter is None:
                from .doc_chat import ChatRateLimiter

                _chat_limiter = ChatRateLimiter(max_requests=25, window_seconds=300.0)
    return _chat_limiter


def _get_register_limiter():
    global _register_limiter
    if _register_limiter is None:
        with _chat_limiter_lock:
            if _register_limiter is None:
                from .doc_chat import ChatRateLimiter

                _register_limiter = ChatRateLimiter(max_requests=15, window_seconds=900.0)
    return _register_limiter


def _get_otp_limiter():
    global _otp_limiter
    if _otp_limiter is None:
        with _chat_limiter_lock:
            if _otp_limiter is None:
                from .doc_chat import ChatRateLimiter

                _otp_limiter = ChatRateLimiter(max_requests=10, window_seconds=900.0)
    return _otp_limiter


def _get_upload_limiter():
    global _upload_limiter
    if _upload_limiter is None:
        with _chat_limiter_lock:
            if _upload_limiter is None:
                from .doc_chat import ChatRateLimiter

                _upload_limiter = ChatRateLimiter(max_requests=25, window_seconds=600.0)
    return _upload_limiter


def _get_convert_executor() -> ThreadPoolExecutor:
    global _convert_executor
    if _convert_executor is None:
        with _executor_lock:
            if _convert_executor is None:
                _convert_executor = ThreadPoolExecutor(
                    max_workers=2, thread_name_prefix="autosuite-convert"
                )
    return _convert_executor


def _get_ai_executor() -> ThreadPoolExecutor:
    global _ai_executor
    if _ai_executor is None:
        with _executor_lock:
            if _ai_executor is None:
                _ai_executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="autosuite-ai"
                )
    return _ai_executor


def _get_chat_executor() -> ThreadPoolExecutor:
    global _chat_executor
    if _chat_executor is None:
        with _executor_lock:
            if _chat_executor is None:
                _chat_executor = ThreadPoolExecutor(
                    max_workers=4, thread_name_prefix="autosuite-doc-chat"
                )
    return _chat_executor


def _sync_cloud_ai_runtime() -> None:
    """Sync encrypted Admin DB Cloud AI settings into doc_chat and ai_filter runtimes."""
    try:
        from .ai_filter import set_cloud_ai_override as set_filter_ai_override
        from .doc_chat import set_cloud_ai_override

        creds = _get_auth_service().get_ai_runtime_credentials()
        if creds.get("has_db_key") == "1":
            set_cloud_ai_override(
                api_key=creds.get("api_key", ""),
                base_url=creds.get("base_url", ""),
                model=creds.get("model", ""),
            )
            set_filter_ai_override(
                api_key=creds.get("api_key", ""),
                base_url=creds.get("base_url", ""),
            )
        else:
            set_cloud_ai_override(api_key="", base_url="", model="")
            set_filter_ai_override(api_key="", base_url="")
    except Exception:
        pass


@asynccontextmanager
async def _lifespan(_app: Starlette) -> AsyncIterator[None]:
    from .staging import cleanup_orphaned_staging_once

    if os.name == "nt":
        loop = asyncio.get_running_loop()
        orig_handler = loop.get_exception_handler()

        def _quiet_win_disconnect(lp, ctx):
            exc = ctx.get("exception")
            if isinstance(exc, ConnectionResetError) and getattr(exc, "winerror", None) == 10054:
                return
            if orig_handler is not None:
                orig_handler(lp, ctx)
            else:
                lp.default_exception_handler(ctx)

        loop.set_exception_handler(_quiet_win_disconnect)

    await run_in_threadpool(cleanup_orphaned_staging_once)
    await run_in_threadpool(lambda: _get_auth_service().ensure_default_admin())
    await run_in_threadpool(_sync_cloud_ai_runtime)

    async def _sweeper() -> None:
        tick = 0
        while True:
            await asyncio.sleep(60.0)
            tick += 1
            try:
                await run_in_threadpool(_store.evict_expired)
                _chat_doc_store.prune_expired()
                if tick % 15 == 0:
                    await run_in_threadpool(_get_auth_service().repo.prune_expired_otps)
            except Exception:
                pass

    sweeper_task = asyncio.create_task(_sweeper())
    try:
        yield
    finally:
        sweeper_task.cancel()
        try:
            await sweeper_task
        except asyncio.CancelledError:
            pass
        # Signal all active workers to cancel cleanly before draining staging dirs
        with _store._lock:
            for rec in _store._jobs.values():
                with rec.lock:
                    rec.cancelled = True
                    rec.cancel_event.set()
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            with _store._lock:
                still_busy = any(r.worker_active for r in _store._jobs.values())
            if not still_busy:
                break
            await asyncio.sleep(0.1)
        global _convert_executor, _ai_executor, _chat_executor
        if _convert_executor is not None:
            _convert_executor.shutdown(wait=False, cancel_futures=True)
            _convert_executor = None
        if _ai_executor is not None:
            _ai_executor.shutdown(wait=False, cancel_futures=True)
            _ai_executor = None
        if _chat_executor is not None:
            _chat_executor.shutdown(wait=False, cancel_futures=True)
            _chat_executor = None
        await run_in_threadpool(_store.clear_all)


def _normalize_image_name(raw_name: str, default_ext: str = ".png") -> str:
    from .naming import _clean_stem

    value = (raw_name or "").strip()
    if "/" in value or "\\" in value:
        raise ValueError("Nhập tên tệp, không nhập đường dẫn thư mục.")
    ext = default_ext if default_ext in {".png", ".jpg"} else ".png"
    low = value.casefold()
    if low.endswith(".png") or low.endswith(".jpg"):
        stem = value[:-4]
    elif low.endswith(".jpeg"):
        stem = value[:-5]
    else:
        stem = value
    return f"{_clean_stem(stem)}{ext}"


def _normalize_for_job(job: Any, raw_name: str) -> str:
    from .naming import normalize_docx_name, normalize_pdf_name, normalize_xlsx_name

    if job.target_format == "docx":
        return normalize_docx_name(raw_name)
    if job.target_format == "xlsx":
        return normalize_xlsx_name(raw_name)
    if job.target_format == "img":
        default_ext = ".jpg" if getattr(job, "image_format", "png") == "jpg" else ".png"
        return _normalize_image_name(raw_name, default_ext)
    return normalize_pdf_name(raw_name)


def _resolve_unique_names(job: Any, names: list[str]) -> list[str]:
    from .naming import normalize_pdf_name, normalize_xlsx_name, resolve_unique_docx_names

    if job.target_format == "docx":
        return resolve_unique_docx_names(names, None)
    if job.target_format == "xlsx":
        reserved_xlsx: set[str] = set()
        xlsx_results: list[str] = []
        for raw in names:
            normalized = normalize_xlsx_name(raw)
            stem = normalized[:-5]
            candidate = normalized
            serial = 1
            while candidate.casefold() in reserved_xlsx:
                candidate = f"{stem} ({serial}).xlsx"
                serial += 1
            reserved_xlsx.add(candidate.casefold())
            xlsx_results.append(candidate)
        return xlsx_results
    if job.target_format == "img":
        default_ext = ".jpg" if getattr(job, "image_format", "png") == "jpg" else ".png"
        reserved_img: set[str] = set()
        img_results: list[str] = []
        for raw in names:
            normalized = _normalize_image_name(raw, default_ext)
            ext = Path(normalized).suffix
            stem = normalized[: -len(ext)]
            candidate = normalized
            serial = 1
            while candidate.casefold() in reserved_img:
                candidate = f"{stem} ({serial}){ext}"
                serial += 1
            reserved_img.add(candidate.casefold())
            img_results.append(candidate)
        return img_results
    reserved: set[str] = set()
    results: list[str] = []
    for raw in names:
        normalized = normalize_pdf_name(raw)
        stem = normalized[:-4]
        candidate = normalized
        serial = 1
        while candidate.casefold() in reserved:
            candidate = f"{stem} ({serial}).pdf"
            serial += 1
        reserved.add(candidate.casefold())
        results.append(candidate)
    return results


def _get_authorized_job(request: Request, job_id: str) -> tuple[JobRecord | None, Response | None]:
    """Fetch a job and enforce per-account ownership BEFORE touching TTL/LRU."""
    record = _store.peek(job_id)
    if record is None:
        return None, JSONResponse(
            {"error": "Lô chuyển đổi không tồn tại hoặc đã hết hạn dọn dẹp."}, status_code=404
        )
    if record.user_id is not None:
        current_user = getattr(request.state, "user", None)
        if current_user is None:
            return None, JSONResponse(
                {"error": "Vui lòng đăng nhập đúng tài khoản sở hữu lô tệp này."}, status_code=401
            )
        if current_user.id != record.user_id and current_user.role != "Admin":
            return None, JSONResponse(
                {"error": "Bạn không có quyền truy cập lô chuyển đổi của tài khoản khác."},
                status_code=403,
            )
    touched = _store.touch(job_id)
    if touched is None:
        return None, JSONResponse(
            {"error": "Lô chuyển đổi không tồn tại hoặc đã hết hạn dọn dẹp."}, status_code=404
        )
    return touched, None


def _safe_staged_output_path(job: Any, output: Any) -> Path | None:
    """Verify output file exists, is not a symlink, and resides strictly inside job.staging_dir."""
    staging_dir = job.staging_dir
    out_path = output.staging_path
    if staging_dir is None or out_path is None:
        return None
    if staging_dir.is_symlink() or out_path.is_symlink():
        return None
    try:
        resolved_root = staging_dir.resolve(strict=True)
        resolved_file = out_path.resolve(strict=True)
        if not resolved_file.is_relative_to(resolved_root):
            return None
        if not resolved_file.is_file():
            return None
        return resolved_file
    except OSError:
        return None


def _source_label_for_output(job: Any, output: Any) -> str:
    ids = output.related_source_ids
    by_id = {s.source_id: s for s in job.sources}
    if len(ids) > 1:
        names = [by_id[sid].original_name for sid in ids if sid in by_id]
        preview = ", ".join(names[:3]) + ("…" if len(names) > 3 else "")
        return f"Ảnh ghép ({len(ids)} tệp: {preview})" if preview else f"Ảnh ghép ({len(ids)} tệp)"
    src = by_id.get(output.source_id)
    return src.original_name if src is not None else "Tệp nguồn"


def _serialize_job(record: JobRecord) -> dict[str, Any]:
    with record.lock:
        job = record.job
        elapsed = 0.0
        if record.started_mono > 0:
            end_t = record.finished_mono if record.finished_mono > 0 else time.monotonic()
            elapsed = round(max(end_t - record.started_mono, 0.05), 2)

        sources_payload = [
            {
                "source_id": s.source_id,
                "original_name": s.original_name,
                "extension": s.extension,
                "byte_size": s.byte_size,
                "status": s.status.value,
                "proposed_output_name": s.proposed_output_name,
                "issues": [
                    {
                        "code": iss.issue_code.value,
                        "severity": iss.severity,
                        "message_vi": iss.message_vi,
                    }
                    for iss in s.issues
                ],
            }
            for s in job.sources
        ]

        outputs_payload = []
        for out in job.outputs:
            staged_file = _safe_staged_output_path(job, out)
            byte_size = staged_file.stat().st_size if staged_file is not None else 0
            final_name = record.edited_names.get(out.output_id, out.final_name)
            ai_sug = record.ai_suggestions.get(out.output_id)
            outputs_payload.append(
                {
                    "output_id": out.output_id,
                    "source_id": out.source_id,
                    "source_label": _source_label_for_output(job, out),
                    "proposed_name": out.proposed_name,
                    "final_name": final_name,
                    "selected": out.output_id in record.selected_ids,
                    "byte_size": byte_size,
                    "page_count": out.page_count or 1,
                    "searchable_text": out.searchable_text,
                    "table_count": out.table_count or 0,
                    "conversion_mode": getattr(out, "conversion_mode", "") or "",
                    "detail_label": getattr(out, "detail_label", "") or "",
                    "has_preview_blocks": bool(out.preview_blocks),
                    "issues": [
                        {
                            "code": iss.issue_code.value,
                            "severity": iss.severity,
                            "message_vi": iss.message_vi,
                        }
                        for iss in out.issues
                    ],
                    "ai_suggestion": (
                        {
                            "decision": ai_sug.decision,
                            "category": ai_sug.category,
                            "suggested_basename": ai_sug.suggested_basename,
                            "reason": ai_sug.reason,
                        }
                        if ai_sug is not None
                        else None
                    ),
                    "ai_error": record.ai_errors.get(out.output_id),
                }
            )

        pct = 100
        if record.status == "queued":
            pct = 5
        elif record.status == "converting":
            if record.progress_total > 0:
                pct = min(96, max(10, int((record.progress_completed / record.progress_total) * 90) + 8))
            else:
                pct = 25

        return {
            "job_id": job.batch_id,
            "status": record.status,
            "target_format": job.target_format,
            "pdf_operation": getattr(job, "pdf_operation", "auto"),
            "ocr_language": job.ocr_language,
            "merge_images": job.merge_images,
            "merged_pdf_name": job.merged_pdf_name,
            "progress": {
                "completed": record.progress_completed,
                "total": record.progress_total,
                "current_file": record.progress_current_file,
                "percent": pct,
            },
            "elapsed_seconds": elapsed,
            "error_message": record.error_message,
            "sources": sources_payload,
            "outputs": outputs_payload,
            "version": record.version,
        }


def _run_conversion_worker(record: JobRecord) -> None:
    from .batch import convert_batch
    from .converter import LibreOfficeConverter, find_libreoffice
    from .models import BatchState, SourceStatus
    from .ocr import OCRProcessor, find_ocrmypdf
    from .validation import IMAGE_EXTENSIONS, OFFICE_EXTENSIONS

    job = record.job
    with record.lock:
        if record.cancelled or record.cancel_event.is_set():
            record.cancelled = True
            cancelled_before_start = True
        else:
            cancelled_before_start = False
            record.worker_active = True
    if cancelled_before_start:
        _store.pop(job.batch_id)
        return
    try:
        valid_sources = [s for s in job.sources if s.status is SourceStatus.VALID]
        with record.lock:
            if record.cancelled:
                return
            record.started_mono = time.monotonic()
            record.last_accessed = record.started_mono
            if not valid_sources:
                job.state = BatchState.REVIEW
                record.status = "review"
                record.finished_mono = time.monotonic()
                record.version += 1
                return
            record.status = "converting"
            record.progress_total = len(valid_sources)
            record.progress_completed = 0
            record.progress_current_file = valid_sources[0].original_name
            record.version += 1

        pdf_op = getattr(job, "pdf_operation", "auto")
        is_docx = job.target_format == "docx"
        is_pdf_tool = pdf_op in {
            "merge_pdf",
            "compress_pdf",
            "split_pdf",
            "pdf_to_img",
            "protect_pdf",
            "unlock_pdf",
            "watermark_pdf",
            "sign_pdf",
            "pdf_to_xlsx",
        }
        need_office = (not is_docx and not is_pdf_tool) and any(
            s.extension in OFFICE_EXTENSIONS for s in valid_sources
        )
        need_ocr = (not is_pdf_tool) and (
            is_docx
            or any(s.extension == ".pdf" or s.extension in IMAGE_EXTENSIONS for s in valid_sources)
        )
        lo_exe = find_libreoffice() if need_office else None
        ocr_exe = find_ocrmypdf() if need_ocr else None
        converter = LibreOfficeConverter(executable=lo_exe) if lo_exe else None
        ocr_proc = OCRProcessor(executable=ocr_exe) if ocr_exe else None

        def _on_progress(completed: int, total: int, source: Any) -> None:
            now = time.monotonic()
            with record.lock:
                record.progress_completed = completed
                record.progress_total = total
                record.progress_current_file = source.original_name
                record.last_accessed = now
                record.version += 1

        if need_office or need_ocr or is_docx:
            with _HEAVY_SEM:
                convert_batch(job, converter, ocr_proc, _on_progress, cancel_event=record.cancel_event)
        else:
            convert_batch(job, converter, ocr_proc, _on_progress, cancel_event=record.cancel_event)

        with record.lock:
            if not record.cancelled:
                record.selected_ids = {out.output_id for out in job.outputs}
                record.edited_names = {out.output_id: out.final_name for out in job.outputs}
                record.progress_completed = record.progress_total
                record.status = "review"
                record.finished_mono = time.monotonic()
                record.last_accessed = record.finished_mono
                record.version += 1

        # Persist personal conversion history for signed-in users
        if not record.cancelled and record.user_id is not None and job.outputs:
            try:
                names_preview = ", ".join(o.final_name for o in job.outputs[:3])
                if len(job.outputs) > 3:
                    names_preview += f" (+{len(job.outputs) - 3})"
                total_out_bytes = sum(
                    sp.stat().st_size
                    for o in job.outputs
                    if (sp := _safe_staged_output_path(job, o)) is not None
                )
                _get_auth_service().repo.add_history(
                    user_id=record.user_id,
                    job_id=job.batch_id,
                    target_format=job.target_format,
                    file_count=len(job.outputs),
                    summary_names=names_preview or "tai-lieu",
                    total_bytes=total_out_bytes,
                )
            except Exception:
                pass
    except Exception as exc:
        with record.lock:
            if not record.cancelled:
                record.status = "failed"
                record.error_message = str(exc) or "Đã xảy ra lỗi khi chuyển đổi tài liệu."
                record.finished_mono = time.monotonic()
                record.version += 1
    finally:
        with record.lock:
            record.worker_active = False
            was_cancelled = record.cancelled
        if was_cancelled:
            _store.pop(job.batch_id)
        else:
            _trim_process_memory()


async def index_page(_request: Request) -> Response:
    index_file = STATIC_DIR / "index.html"
    return FileResponse(
        index_file,
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "X-Frame-Options": "SAMEORIGIN",
        },
    )


async def health_check(_request: Request) -> Response:
    return PlainTextResponse("ok", headers={"Cache-Control": "no-store"})


async def api_capabilities(_request: Request) -> Response:
    from .converter import find_libreoffice
    from .ocr import SUPPORTED_OCR_LANGUAGES, find_ocrmypdf, find_tesseract
    from .validation import IMAGE_EXTENSIONS, OFFICE_EXTENSIONS, REJECTED_EXTENSIONS, ensure_heif_support

    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    ai_cfg = await run_in_threadpool(_get_auth_service().get_ai_config_safe)
    return JSONResponse(
        {
            "max_files_per_batch": _MAX_FILES,
            "max_single_file_bytes": _MAX_SINGLE_BYTES,
            "max_batch_bytes": _MAX_BATCH_BYTES,
            "office_extensions": sorted(OFFICE_EXTENSIONS),
            "image_extensions": sorted(IMAGE_EXTENSIONS),
            "rejected_extensions": sorted(REJECTED_EXTENSIONS),
            "ocr_languages": list(SUPPORTED_OCR_LANGUAGES),
            "libreoffice_ready": bool(find_libreoffice()),
            "ocr_ready": bool(find_ocrmypdf() and find_tesseract()),
            "heic_ready": bool(ensure_heif_support()),
            "openai_key_configured": bool(ai_cfg.get("configured", False)),
            "require_auth": bool(sec.get("require_auth", False)),
            "allow_registration": bool(sec.get("allow_registration", True)),
            "smtp_configured": bool(sec.get("smtp_configured", False)),
            "require_email_otp": bool(sec.get("require_email_otp", False)),
            "email_otp_required": bool(sec.get("email_otp_required", False)),
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_create_job(request: Request) -> Response:
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    current_user = getattr(request.state, "user", None)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Quản trị viên đã bật chế độ yêu cầu đăng nhập. Vui lòng đăng nhập để xử lý tệp."},
            status_code=401,
        )

    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_up, retry_after = _get_upload_limiter().check_and_record(limiter_key)
    if not ok_up:
        return JSONResponse(
            {"error": f"Bạn gửi quá nhiều lượt xử lý liên tiếp. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > (_MAX_BATCH_BYTES + _MAX_MULTIPART_OVERHEAD):
                return JSONResponse(
                    {
                        "error": "Tổng dung lượng mỗi lô tối đa 500 MB. Hãy chia thành nhiều lô nhỏ hơn."
                    },
                    status_code=413,
                )
        except ValueError:
            pass

    from .batch import create_batch_job
    from .staging import cleanup_batch_staging

    try:
        async with request.form(
            max_files=_MAX_FILES,
            max_fields=128,
            max_part_size=3 * 1024 * 1024,
        ) as form:
            uploads = [item for item in form.getlist("files") if hasattr(item, "read")]
            if not uploads:
                return JSONResponse({"error": "Hãy chọn ít nhất một tệp."}, status_code=400)

            target_format = str(form.get("target_format") or "pdf").strip().lower()
            ocr_language = str(form.get("ocr_language") or "vie").strip()
            word_mode = str(form.get("word_mode") or "layout").strip().lower()
            merge_raw = str(form.get("merge_images") or "false").strip().lower()
            merge_images = merge_raw in {"1", "true", "yes", "on"}
            merged_pdf_name = str(form.get("merged_pdf_name") or "Anh-gop.pdf").strip() or "Anh-gop.pdf"
            pdf_operation = str(form.get("pdf_operation") or "auto").strip().lower()
            compress_level = str(form.get("compress_level") or "balanced").strip().lower()
            page_ranges = str(form.get("page_ranges") or "").strip()
            try:
                rotation = int(str(form.get("rotation") or "0").strip() or "0")
            except ValueError:
                rotation = 0
            split_each_raw = str(form.get("split_each_page") or "false").strip().lower()
            split_each_page = split_each_raw in {"1", "true", "yes", "on"}
            page_plan_json = str(form.get("page_plan") or "").strip()[:60_000]
            image_format = str(form.get("image_format") or "png").strip().lower()
            pdf_password = str(form.get("pdf_password") or "")[:100]
            watermark_text = str(form.get("watermark_text") or "").strip()[:80]
            add_pg_raw = str(form.get("add_page_numbers") or "false").strip().lower()
            add_page_numbers = add_pg_raw in {"1", "true", "yes", "on"}
            signature_data = str(form.get("signature_data") or "").strip()[:3_000_000]
            sign_page = str(form.get("sign_page") or "last").strip()[:40]
            sign_position = str(form.get("sign_position") or "bottom_right").strip()[:30]
            try:
                sign_scale = int(str(form.get("sign_scale") or "24").strip() or "24")
            except ValueError:
                sign_scale = 24

            def _stage_sync():
                return create_batch_job(
                    uploads,
                    None,
                    ocr_language=ocr_language,
                    merge_images=merge_images,
                    merged_pdf_name=merged_pdf_name,
                    target_format=target_format,
                    word_mode=word_mode,
                    pdf_operation=pdf_operation,
                    compress_level=compress_level,
                    page_ranges=page_ranges,
                    rotation=rotation,
                    split_each_page=split_each_page,
                    page_plan_json=page_plan_json,
                    image_format=image_format,
                    pdf_password=pdf_password,
                    watermark_text=watermark_text,
                    add_page_numbers=add_page_numbers,
                    signature_data=signature_data,
                    sign_page=sign_page,
                    sign_position=sign_position,
                    sign_scale=sign_scale,
                )

            try:
                job = await run_in_threadpool(_stage_sync)
            finally:
                for up in uploads:
                    close_fn = getattr(up, "close", None)
                    if callable(close_fn):
                        try:
                            res = close_fn()
                            if asyncio.iscoroutine(res):
                                await res
                        except Exception:
                            pass
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        msg = str(exc)
        if "Too many files" in msg or "maximum number of files" in msg.lower():
            return JSONResponse(
                {"error": f"Mỗi lô nhận tối đa {_MAX_FILES} tệp."}, status_code=400
            )
        return JSONResponse(
            {"error": "Không đọc được dữ liệu tải lên. Hãy kiểm tra lại tệp đã chọn."},
            status_code=400,
        )

    now = time.monotonic()
    current_user = getattr(request.state, "user", None)
    record = JobRecord(
        job=job,
        created_mono=now,
        last_accessed=now,
        user_id=current_user.id if current_user is not None else None,
        status="queued",
    )
    if not _store.put(record):
        await run_in_threadpool(cleanup_batch_staging, job.staging_dir)
        job.staging_dir = None
        return JSONResponse(
            {"error": "Máy chủ đang xử lý tối đa số lô đồng thời. Vui lòng thử lại sau ít giây."},
            status_code=429,
        )

    try:
        _get_convert_executor().submit(_run_conversion_worker, record)
    except Exception:
        _store.pop(job.batch_id)
        return JSONResponse(
            {"error": "Không thể khởi chạy tác vụ xử lý lúc này. Vui lòng thử lại."},
            status_code=503,
        )
    return JSONResponse(_serialize_job(record), status_code=202, headers={"Cache-Control": "no-store"})


async def api_get_job(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Không tìm thấy lô chuyển đổi."}, status_code=404)
    return JSONResponse(_serialize_job(record), headers={"Cache-Control": "no-store"})


async def api_job_events(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Không tìm thấy lô chuyển đổi."}, status_code=404)

    async def _event_stream() -> AsyncIterator[bytes]:
        last_ver = -1
        ticks = 0
        while True:
            if await request.is_disconnected():
                break
            if _store.peek(job_id) is None:
                break
            with record.lock:
                cur_ver = record.version
            if cur_ver != last_ver:
                snapshot = _serialize_job(record)
                last_ver = snapshot["version"]
                status = snapshot["status"]
                if status in {"review", "failed", "cancelled"}:
                    payload = json.dumps(snapshot, ensure_ascii=False)
                    yield f"event: done\ndata: {payload}\n\n".encode("utf-8")
                    break
                progress_payload = {
                    **snapshot["progress"],
                    "sources": [
                        {"original_name": s["original_name"], "status": s["status"]}
                        for s in snapshot["sources"]
                    ],
                }
                payload = json.dumps(progress_payload, ensure_ascii=False)
                yield f"event: progress\ndata: {payload}\n\n".encode("utf-8")
            else:
                ticks += 1
                if ticks % 50 == 0:
                    yield b": keepalive\n\n"
            await asyncio.sleep(0.15)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def api_update_outputs(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Không tìm thấy lô chuyển đổi."}, status_code=404)

    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu JSON không hợp lệ."}, status_code=400)

    names_in = body.get("names")
    selected_in = body.get("selected_ids")

    with record.lock:
        if record.status != "review":
            return JSONResponse(
                {"error": "Lô chuyển đổi chưa hoàn tất để cập nhật danh sách đầu ra."},
                status_code=409,
            )
        job = record.job
        valid_out_ids = {o.output_id for o in job.outputs}
        if isinstance(selected_in, list):
            record.selected_ids = {str(oid) for oid in selected_in if str(oid) in valid_out_ids}
        if isinstance(names_in, dict):
            temp_names = dict(record.edited_names)
            for oid, raw_name in names_in.items():
                if oid in valid_out_ids and isinstance(raw_name, str):
                    try:
                        temp_names[oid] = _normalize_for_job(job, raw_name)
                    except ValueError as exc:
                        return JSONResponse({"error": str(exc)}, status_code=400)
            ordered_ids = [o.output_id for o in job.outputs]
            unique = _resolve_unique_names(
                job, [temp_names.get(oid, "tai-lieu") for oid in ordered_ids]
            )
            by_oid = {o.output_id: o for o in job.outputs}
            for oid, u_name in zip(ordered_ids, unique, strict=True):
                record.edited_names[oid] = u_name
                if oid in by_oid:
                    by_oid[oid].final_name = u_name
        record.version += 1

    return JSONResponse(_serialize_job(record), headers={"Cache-Control": "no-store"})


def _media_type_for_output(job: Any, staged_file: Path) -> str:
    ext = staged_file.suffix.casefold()
    if job.target_format == "docx" or ext == ".docx":
        return _MIME_DOCX
    if job.target_format == "xlsx" or ext == ".xlsx":
        return _MIME_XLSX
    if ext == ".png":
        return _MIME_PNG
    if ext in {".jpg", ".jpeg"}:
        return _MIME_JPEG
    return _MIME_PDF


async def api_pdf_thumbnails(request: Request) -> Response:
    """Render lightweight JPEG thumbnails for the visual PDF Page Organizer."""
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    current_user = getattr(request.state, "user", None)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để xem trước trang PDF."},
            status_code=401,
        )
    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_up, retry_after = _get_upload_limiter().check_and_record(limiter_key)
    if not ok_up:
        return JSONResponse(
            {"error": f"Bạn thao tác quá nhanh. Thử lại sau {retry_after} giây."},
            status_code=429,
        )

    from .converter import ConversionError
    from .pdf_tools import render_pdf_thumbnails

    max_thumb_bytes = 40 * 1024 * 1024
    cl = request.headers.get("content-length")
    if cl:
        try:
            if int(cl) > max_thumb_bytes + 256 * 1024:
                return JSONResponse({"error": "Tệp PDF xem trước cần nhỏ hơn 40 MB."}, status_code=413)
        except ValueError:
            pass

    tmp_path: Path | None = None
    try:
        async with request.form(max_files=2, max_fields=8, max_part_size=65_536) as form:
            up = form.get("file")
            if up is None or not hasattr(up, "read"):
                return JSONResponse({"error": "Vui lòng gửi tệp .pdf."}, status_code=400)
            fname = str(getattr(up, "filename", "") or "doc.pdf")
            if not fname.lower().endswith(".pdf"):
                return JSONResponse({"error": "Chỉ hỗ trợ xem trước trang đối với tệp .pdf."}, status_code=400)
            tmp_fd, tmp_name = tempfile.mkstemp(prefix="as-thumb-", suffix=".pdf")
            tmp_path = Path(tmp_name)
            written = 0
            with os.fdopen(tmp_fd, "wb") as tf:
                while True:
                    chunk = await up.read(65_536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_thumb_bytes:
                        return JSONResponse({"error": "Tệp PDF xem trước cần nhỏ hơn 40 MB."}, status_code=413)
                    tf.write(chunk)
            if written == 0:
                return JSONResponse({"error": "Tệp PDF rỗng (0 B)."}, status_code=400)

            def _render_guarded():
                with _HEAVY_SEM:
                    return render_pdf_thumbnails(tmp_path)

            result = await run_in_threadpool(_render_guarded)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except ConversionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        return JSONResponse({"error": "Không thể tạo ảnh thu nhỏ các trang PDF."}, status_code=400)
    finally:
        if tmp_path is not None:
            _safe_unlink(tmp_path)


async def api_download_single(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Tệp tải xuống đã hết hạn hoặc không tồn tại."}, status_code=404)
    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)

    leased = True
    try:
        with record.lock:
            output_id = (
                request.path_params.get("output_id")
                or request.query_params.get("output_id")
                or ""
            ).strip()
            if not output_id and len(record.job.outputs) == 1:
                output_id = record.job.outputs[0].output_id
            if not _HEX_ID_RE.match(output_id):
                return JSONResponse({"error": "Mã tệp đầu ra không hợp lệ."}, status_code=400)

            output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            if output is None:
                return JSONResponse({"error": "Không tìm thấy tệp đầu ra."}, status_code=404)

            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)

            requested_name = (
                request.query_params.get("name")
                or request.query_params.get("filename")
                or record.edited_names.get(output_id)
                or output.final_name
            )
            try:
                safe_name = _normalize_for_job(record.job, requested_name)
            except ValueError:
                safe_name = output.final_name
            mime = _media_type_for_output(record.job, staged_file)

        try:
            stat_res = staged_file.stat()
        except OSError:
            return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)

        leased = False
        return FileResponse(
            path=staged_file,
            status_code=200,
            media_type=mime,
            stat_result=stat_res,
            filename=None,
            background=BackgroundTask(_store.release_lease, record),
            headers={
                "Content-Disposition": build_content_disposition("attachment", safe_name),
                "Accept-Ranges": "bytes",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    finally:
        if leased:
            _store.release_lease(record)


def _build_temp_zip(job: Any, items: list[tuple[Path, str]]) -> Path:
    staging_dir = job.staging_dir
    if staging_dir is None or staging_dir.is_symlink():
        raise FileNotFoundError("Vùng tạm không hợp lệ.")
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".bundle-", suffix=".zip", dir=staging_dir, delete=False
    ) as tmp:
        zip_path = Path(tmp.name)
    try:
        with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_STORED) as zf:
            for file_path, arcname in items:
                zf.write(file_path, arcname=arcname)
        return zip_path
    except BaseException:
        _safe_unlink(zip_path)
        raise


async def api_download_zip(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Lô tải xuống không tồn tại hoặc đã hết hạn."}, status_code=404)
    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)

    leased = True
    try:
        has_ids_param = "ids" in request.query_params
        ids_param = request.query_params.get("ids", "").strip()
        names_param = request.query_params.get("names", "").strip()
        custom_names: dict[str, str] = {}
        if names_param:
            try:
                parsed_names = json.loads(names_param)
                if isinstance(parsed_names, dict):
                    custom_names = {str(k): str(v) for k, v in parsed_names.items()}
            except Exception:
                pass

        with record.lock:
            job = record.job
            if has_ids_param:
                wanted = {part.strip() for part in ids_param.split(",") if _HEX_ID_RE.match(part.strip())}
            else:
                wanted = set(record.selected_ids)

            chosen_outputs = [o for o in job.outputs if o.output_id in wanted]
            raw_names: list[str] = []
            staged_paths: list[Path] = []
            for out in chosen_outputs:
                sp = _safe_staged_output_path(job, out)
                if sp is None:
                    continue
                candidate_raw = (
                    custom_names.get(out.output_id)
                    or record.edited_names.get(out.output_id)
                    or out.final_name
                )
                try:
                    norm = _normalize_for_job(job, candidate_raw)
                except ValueError:
                    norm = out.final_name
                staged_paths.append(sp)
                raw_names.append(norm)

            if not staged_paths:
                return JSONResponse({"error": "Không có tệp hợp lệ để nén ZIP."}, status_code=400)
            unique_names = _resolve_unique_names(job, raw_names)
            items = list(zip(staged_paths, unique_names, strict=True))
            target_fmt = job.target_format

        try:
            zip_path = await run_in_threadpool(_build_temp_zip, record.job, items)
            stat_res = zip_path.stat()
        except OSError:
            return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)

        if target_fmt == "docx":
            zip_label = "AutoSuite-Word.zip"
        elif target_fmt == "xlsx":
            zip_label = "AutoSuite-Excel.zip"
        elif target_fmt == "img":
            zip_label = "AutoSuite-Images.zip"
        else:
            zip_label = "AutoSuite-PDF.zip"

        def _cleanup_zip_and_release() -> None:
            _safe_unlink(zip_path)
            _store.release_lease(record)

        leased = False
        return FileResponse(
            path=zip_path,
            status_code=200,
            media_type="application/zip",
            stat_result=stat_res,
            filename=None,
            background=BackgroundTask(_cleanup_zip_and_release),
            headers={
                "Content-Disposition": build_content_disposition("attachment", zip_label),
                "Accept-Ranges": "bytes",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    finally:
        if leased:
            _store.release_lease(record)


async def api_view_output_inline(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    output_id = request.path_params.get("output_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None or not _HEX_ID_RE.match(output_id):
        return err or JSONResponse({"error": "Không tìm thấy tệp xem trước."}, status_code=404)
    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Tệp xem trước không còn khả dụng."}, status_code=404)

    leased = True
    try:
        with record.lock:
            output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            if output is None:
                return JSONResponse({"error": "Không tìm thấy tệp xem trước."}, status_code=404)

            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return JSONResponse({"error": "Tệp xem trước không còn khả dụng."}, status_code=404)

            safe_name = record.edited_names.get(output_id, output.final_name)
            is_docx = record.job.target_format == "docx" or staged_file.suffix.casefold() == ".docx"
            if is_docx:
                return JSONResponse(
                    {
                        "output_id": output.output_id,
                        "final_name": safe_name,
                        "page_count": output.page_count or 1,
                        "table_count": output.table_count or 0,
                        "blocks": output.preview_blocks or [],
                    },
                    headers={"Cache-Control": "no-store"},
                )
            mime = _media_type_for_output(record.job, staged_file)

        try:
            stat_res = staged_file.stat()
        except OSError:
            return JSONResponse({"error": "Tệp xem trước không còn khả dụng."}, status_code=404)

        leased = False
        return FileResponse(
            path=staged_file,
            status_code=200,
            media_type=mime,
            stat_result=stat_res,
            filename=None,
            background=BackgroundTask(_store.release_lease, record),
            headers={
                "Content-Disposition": build_content_disposition("inline", safe_name),
                "Accept-Ranges": "bytes",
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "SAMEORIGIN",
            },
        )
    finally:
        if leased:
            _store.release_lease(record)


async def api_preview_blocks(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    output_id = request.path_params.get("output_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None or not _HEX_ID_RE.match(output_id):
        return err or JSONResponse({"error": "Không tìm thấy nội dung xem trước."}, status_code=404)

    with record.lock:
        output = next((o for o in record.job.outputs if o.output_id == output_id), None)
        if output is None:
            return JSONResponse({"error": "Không tìm thấy nội dung xem trước."}, status_code=404)
        payload = {
            "output_id": output.output_id,
            "final_name": record.edited_names.get(output_id, output.final_name),
            "page_count": output.page_count or 1,
            "table_count": output.table_count or 0,
            "conversion_mode": getattr(output, "conversion_mode", "") or "",
            "blocks": list(output.preview_blocks or []),
        }

    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


_SAFE_MEDIA_RE = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")
_SAFE_MEDIA_MIMES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_MAX_MEDIA_BYTES = 10 * 1024 * 1024


async def api_docx_media(request: Request) -> Response:
    """Serve embedded image previews directly from a staged .docx archive."""
    job_id = request.path_params.get("job_id", "")
    output_id = request.path_params.get("output_id", "")
    media_name = request.path_params.get("media_name", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None:
        return err
    media_ext = Path(media_name).suffix.lower()
    mime = _SAFE_MEDIA_MIMES.get(media_ext)
    if (
        record is None
        or not _HEX_ID_RE.match(output_id)
        or not _SAFE_MEDIA_RE.match(media_name)
        or ".." in media_name
        or mime is None
    ):
        return Response(status_code=404)

    if not _store.acquire_lease(record):
        return Response(status_code=404)
    try:
        with record.lock:
            output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            if output is None:
                return Response(status_code=404)
            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return Response(status_code=404)

        def _read_media() -> bytes | None:
            try:
                with zipfile.ZipFile(staged_file, "r") as zf:
                    with zf.open(f"word/media/{media_name}", "r") as stream:
                        chunk = stream.read(_MAX_MEDIA_BYTES + 1)
                    if len(chunk) > _MAX_MEDIA_BYTES:
                        return None
                    return chunk
            except (OSError, KeyError, zipfile.BadZipFile):
                return None

        data = await run_in_threadpool(_read_media)
    finally:
        _store.release_lease(record)
    if data is None:
        return Response(status_code=404)
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def api_job_report(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    fmt = request.path_params.get("fmt", "json").lower()
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Không tìm thấy lô báo cáo."}, status_code=404)

    from .reporting import build_batch_report, format_report_csv, format_report_json

    with record.lock:
        report = build_batch_report(
            record.job,
            record.ai_suggestions,
            ai_provider=record.ai_provider or None,
            ai_model=record.ai_model or None,
            edited_names=record.edited_names,
            selected_ids=record.selected_ids,
            include_staged_as_succeeded=True,
        )
        report["destination"] = "browser-download"

    if fmt == "csv":
        data = format_report_csv(report)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": build_content_disposition(
                    "attachment", f"autosuite-report-{job_id[:8]}.csv"
                ),
                "Cache-Control": "no-store",
            },
        )
    data = format_report_json(report)
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": build_content_disposition(
                "attachment", f"autosuite-report-{job_id[:8]}.json"
            ),
            "Cache-Control": "no-store",
        },
    )


async def api_ai_models(request: Request) -> Response:
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    if sec.get("require_auth", False) and getattr(request.state, "user", None) is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để kiểm tra cấu hình AI."},
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    from .ai_filter import LocalAIError, list_local_models

    loop = asyncio.get_running_loop()

    def _fetch_models() -> tuple[bool, list[str]]:
        try:
            return True, list_local_models()
        except LocalAIError:
            return False, []

    ollama_ok, models = await loop.run_in_executor(_get_ai_executor(), _fetch_models)
    ai_creds = await run_in_threadpool(_get_auth_service().get_ai_runtime_credentials)
    return JSONResponse(
        {
            "ollama_running": ollama_ok,
            "models": models,
            "openai_key_configured": bool(ai_creds.get("api_key")),
            "default_openai_model": ai_creds.get("model") or "gpt-4o-mini",
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_ai_classify(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Không tìm thấy lô chuyển đổi."}, status_code=404)
    current_user = getattr(request.state, "user", None)
    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_ai, retry_after = _get_chat_limiter().check_and_record(limiter_key)
    if not ok_ai:
        return JSONResponse(
            {"error": f"Bạn gọi AI phân loại quá nhanh. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    if record.job.target_format != "pdf":
        return JSONResponse(
            {"error": "Tính năng phân loại PDF chỉ áp dụng cho đầu ra PDF."}, status_code=400
        )

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Dữ liệu JSON không hợp lệ."}, status_code=400)

    provider = str(body.get("provider") or "ollama").strip().lower()
    model = str(body.get("model") or "").strip()
    filter_request = str(body.get("filter_request") or "").strip()
    cloud_consent = bool(body.get("cloud_consent"))

    if provider not in {"ollama", "openai"}:
        return JSONResponse({"error": "Nhà cung cấp AI không hợp lệ."}, status_code=400)
    if not model or not filter_request:
        return JSONResponse({"error": "Hãy nhập tên model và tiêu chí phân loại."}, status_code=400)
    if provider == "openai" and not cloud_consent:
        return JSONResponse(
            {"error": "Cần xác nhận đồng ý gửi trích đoạn PDF tới OpenAI API."}, status_code=400
        )

    from .ai_filter import LocalAIError, classify_pdf_batch

    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)
    try:
        await run_in_threadpool(_sync_cloud_ai_runtime)
        items: list[tuple[str, Path, str]] = []
        with record.lock:
            if record.status != "review":
                return JSONResponse(
                    {"error": "Lô chuyển đổi chưa hoàn tất để chạy phân loại AI."},
                    status_code=409,
                )
            for out in record.job.outputs:
                sp = _safe_staged_output_path(record.job, out)
                if sp is not None:
                    items.append((out.output_id, sp, _source_label_for_output(record.job, out)))

        if not items:
            return JSONResponse({"error": "Không có tệp PDF hợp lệ để phân loại."}, status_code=400)

        loop = asyncio.get_running_loop()

        def _classify_sync():
            return classify_pdf_batch(
                items,
                provider=provider,
                model=model,
                filter_request=filter_request,
                allow_cloud=cloud_consent,
            )

        try:
            results = await loop.run_in_executor(_get_ai_executor(), _classify_sync)
        except (LocalAIError, ValueError, OSError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        with record.lock:
            record.ai_provider = provider
            record.ai_model = model
            record.ai_filter_request = filter_request
            record.ai_suggestions.clear()
            record.ai_errors.clear()
            for res in results:
                if res.suggestion is not None:
                    record.ai_suggestions[res.item_id] = res.suggestion
                elif res.error:
                    record.ai_errors[res.item_id] = res.error
            record.version += 1

        return JSONResponse(_serialize_job(record), headers={"Cache-Control": "no-store"})
    finally:
        _store.release_lease(record)


async def api_chat_status(request: Request) -> Response:
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    if sec.get("require_auth", False) and getattr(request.state, "user", None) is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để sử dụng Trợ lý AI."},
            status_code=401,
            headers={"Cache-Control": "no-store"},
        )
    from .doc_chat import detect_chat_backend

    info = await run_in_threadpool(detect_chat_backend)
    return JSONResponse(info, headers={"Cache-Control": "no-store"})


async def api_job_chat(request: Request) -> Response:
    from .doc_chat import (
        MAX_USER_MESSAGE_CHARS,
        extract_document_pages,
        stream_document_answer,
    )

    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse(
            {"error": "Phiên tài liệu không tồn tại hoặc đã hết hạn."}, status_code=404
        )

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Dữ liệu yêu cầu không hợp lệ."}, status_code=400)
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Dữ liệu yêu cầu không hợp lệ."}, status_code=400)

    question = str(payload.get("message") or "").strip()
    if not question:
        return JSONResponse({"error": "Vui lòng nhập câu hỏi về tài liệu."}, status_code=400)
    if len(question) > MAX_USER_MESSAGE_CHARS:
        return JSONResponse(
            {"error": f"Câu hỏi tối đa {MAX_USER_MESSAGE_CHARS} ký tự."}, status_code=400
        )

    output_id = str(payload.get("output_id") or "").strip()
    provider = str(payload.get("provider") or "auto").strip().lower()
    if provider not in {"auto", "ollama", "openai", "instant_local"}:
        provider = "auto"
    cloud_consent = bool(payload.get("cloud_consent", False))
    raw_history = payload.get("history")
    history: list[dict[str, str]] = []
    if isinstance(raw_history, list):
        for turn in raw_history[-8:]:
            if isinstance(turn, dict):
                role = str(turn.get("role") or "").strip().lower()
                content = str(turn.get("content") or "").strip()
                if role in {"user", "assistant"} and content:
                    history.append({"role": role, "content": content[:800]})

    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Phiên tài liệu không còn khả dụng."}, status_code=404)

    try:
        with record.lock:
            if record.status != "review" or not record.job.outputs:
                return JSONResponse(
                    {"error": "Tài liệu chưa xử lý xong hoặc không có tệp kết quả."}, status_code=409
                )
            if output_id:
                if not _HEX_ID_RE.match(output_id):
                    return JSONResponse({"error": "Mã tệp đầu ra không hợp lệ."}, status_code=400)
                output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            else:
                output = record.job.outputs[0]
            if output is None:
                return JSONResponse({"error": "Không tìm thấy tệp kết quả."}, status_code=404)
            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)
            ext = staged_file.suffix.casefold()
            if ext not in {".pdf", ".docx"}:
                return JSONResponse(
                    {"error": "Trợ lý hỏi đáp hỗ trợ tài liệu PDF và Word (.docx)."},
                    status_code=400,
                )
            doc_name = record.edited_names.get(output.output_id) or output.final_name
            cached_pages = record.doc_pages_cache.get(output.output_id)

        user = getattr(request.state, "user", None)
        limiter_key = f"u:{user.id}" if user is not None else f"ip:{_get_client_ip(request)}"
        allowed_chat, retry_after = _get_chat_limiter().check_and_record(limiter_key)
        if not allowed_chat:
            return JSONResponse(
                {
                    "error": f"Bạn gửi câu hỏi quá nhanh. Vui lòng đợi khoảng {retry_after} giây rồi thử lại."
                },
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )

        if cached_pages is None:
            pages = await run_in_threadpool(extract_document_pages, staged_file)
            with record.lock:
                record.doc_pages_cache[output.output_id] = pages
        else:
            pages = cached_pages
    finally:
        _store.release_lease(record)

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any] | None] = asyncio.Queue()
    stop_flag = threading.Event()

    def _enqueue(item: tuple[str, Any] | None) -> None:
        if stop_flag.is_set() and item is not None:
            return
        if loop.is_closed():
            stop_flag.set()
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except RuntimeError:
            stop_flag.set()

    def _producer() -> None:
        try:
            meta, token_iter = stream_document_answer(
                doc_name,
                pages,
                question,
                history,
                provider=provider,
                cloud_consent=cloud_consent,
            )
            _enqueue(("meta", meta))
            for delta in token_iter:
                if stop_flag.is_set():
                    break
                if delta:
                    _enqueue(("delta", {"text": delta}))
            _enqueue(("done", {"ok": True}))
        except Exception:
            _enqueue(("error", {"error": "Không thể hoàn tất câu trả lời lúc này. Vui lòng thử lại."}))
        finally:
            _enqueue(None)

    _get_chat_executor().submit(_producer)

    async def _sse_stream():
        try:
            while True:
                if await request.is_disconnected():
                    stop_flag.set()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                ev_name, ev_data = item
                yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"
        finally:
            stop_flag.set()

    return StreamingResponse(
        _sse_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


async def api_chat_upload(request: Request) -> Response:
    """Upload a PDF/DOCX/PPTX/XLSX/TXT/Image directly into the floating AI chatbot for instant Q&A."""
    from .doc_chat import extract_document_pages

    current_user = getattr(request.state, "user", None)
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Quản trị viên đã bật chế độ yêu cầu đăng nhập. Vui lòng đăng nhập để dùng Trợ lý AI."},
            status_code=401,
        )

    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_up, retry_after = _get_upload_limiter().check_and_record(limiter_key)
    if not ok_up:
        return JSONResponse(
            {"error": f"Bạn thao tác quá nhanh. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    _CHAT_EXTS = {
        ".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md", ".csv",
        ".png", ".jpg", ".jpeg", ".webp", ".bmp",
    }
    max_chat_bytes = 20 * 1024 * 1024
    cl = request.headers.get("content-length")
    if cl:
        try:
            if int(cl) > max_chat_bytes + 256 * 1024:
                return JSONResponse({"error": "Tệp đính kèm chat tối đa 20 MB."}, status_code=413)
        except ValueError:
            pass
    try:
        async with request.form(max_files=1, max_fields=8, max_part_size=65_536) as form:
            up = form.get("file")
            if up is None or not hasattr(up, "read"):
                return JSONResponse(
                    {"error": "Vui lòng chọn 1 tệp PDF, Word, PowerPoint, Excel, Ảnh hoặc TXT."},
                    status_code=400,
                )
            orig_name = Path(str(getattr(up, "filename", "") or "tai-lieu.pdf")).name
            ext = Path(orig_name).suffix.lower()
            if ext not in _CHAT_EXTS:
                return JSONResponse(
                    {
                        "error": "Trợ lý chat hỗ trợ đọc trực tiếp .pdf, .docx, .pptx, .xlsx, .txt, .csv và ảnh (.png/.jpg/.webp)."
                    },
                    status_code=400,
                )

            max_chat_bytes = 20 * 1024 * 1024
            tmp_fd, tmp_name = tempfile.mkstemp(prefix="as-chat-", suffix=ext)
            tmp_path = Path(tmp_name)
            written = 0
            try:
                with os.fdopen(tmp_fd, "wb") as fh:
                    while True:
                        chunk = await up.read(65_536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_chat_bytes:
                            return JSONResponse(
                                {"error": "Tệp đính kèm chat tối đa 20 MB."},
                                status_code=413,
                            )
                        fh.write(chunk)
                if written == 0:
                    return JSONResponse({"error": "Tệp rỗng (0 B)."}, status_code=400)

                def _extract_guarded():
                    if ext in {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                        with _HEAVY_SEM:
                            return extract_document_pages(tmp_path)
                    return extract_document_pages(tmp_path)

                pages = await run_in_threadpool(_extract_guarded)
            finally:
                _safe_unlink(tmp_path)
    except Exception:
        return JSONResponse({"error": "Không đọc được tệp đính kèm."}, status_code=400)

    if not pages:
        return JSONResponse(
            {
                "error": "Tệp chưa có lớp chữ (PDF ảnh scan hoặc đang khóa mật khẩu). Hãy dùng tab Scan/OCR trước rồi hỏi đáp."
            },
            status_code=422,
        )

    owner_id = current_user.id if current_user is not None else None
    doc_id = _chat_doc_store.put(orig_name, pages, owner_id)
    return JSONResponse(
        {
            "ok": True,
            "doc_id": doc_id,
            "doc_name": orig_name,
            "page_count": len(pages),
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_chat_assistant(request: Request) -> Response:
    """Floating site-wide AI Chatbot (Ollama local / AutoSuite guide / attached doc Q&A)."""
    from .doc_chat import stream_assistant_reply

    current_user = getattr(request.state, "user", None)
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để trò chuyện với Trợ lý AI."},
            status_code=401,
        )

    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok, retry_after = _get_chat_limiter().check_and_record(limiter_key)
    if not ok:
        return JSONResponse(
            {"error": f"Bạn gửi quá nhiều câu hỏi liên tiếp. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu câu hỏi không hợp lệ."}, status_code=400)

    question = str(body.get("message") or "").strip()
    if not question:
        return JSONResponse({"error": "Vui lòng nhập câu hỏi."}, status_code=400)
    history = body.get("history") if isinstance(body.get("history"), list) else []
    provider = str(body.get("provider") or "auto").strip().lower()
    doc_id = str(body.get("doc_id") or "").strip()
    cloud_consent = bool(body.get("cloud_consent", False))

    pages = None
    doc_name = ""
    if doc_id:
        owner_id = current_user.id if current_user is not None else None
        ctx = _chat_doc_store.get(doc_id, owner_id)
        if ctx is None:
            return JSONResponse(
                {"error": "Tệp đính kèm trong khung chat đã hết hạn. Vui lòng đính kèm lại."},
                status_code=404,
            )
        pages = ctx["pages"]
        doc_name = ctx["doc_name"]

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, Any] | None] = asyncio.Queue()
    stop_flag = threading.Event()

    def _enqueue(item: tuple[str, Any] | None) -> None:
        if stop_flag.is_set() and item is not None:
            return
        if loop.is_closed():
            stop_flag.set()
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, item)
        except RuntimeError:
            stop_flag.set()

    def _producer() -> None:
        try:
            _sync_cloud_ai_runtime()
            meta, token_iter = stream_assistant_reply(
                question,
                history,
                provider=provider,
                pages=pages,
                doc_name=doc_name,
                cloud_consent=cloud_consent,
            )
            _enqueue(("meta", meta))
            for delta in token_iter:
                if stop_flag.is_set():
                    break
                if delta:
                    _enqueue(("delta", {"text": delta}))
            _enqueue(("done", {"ok": True}))
        except Exception:
            _enqueue(("error", {"error": "Trợ lý AI đang bận, vui lòng thử lại sau giây lát."}))
        finally:
            _enqueue(None)

    _get_chat_executor().submit(_producer)

    async def _sse_stream():
        try:
            while True:
                if await request.is_disconnected():
                    stop_flag.set()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                ev_name, ev_data = item
                yield f"event: {ev_name}\ndata: {json.dumps(ev_data, ensure_ascii=False)}\n\n"
        finally:
            stop_flag.set()

    return StreamingResponse(
        _sse_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


async def api_output_text(request: Request) -> Response:
    """Return full extracted text of a PDF/DOCX output (JSON or downloadable .TXT)."""
    from .doc_chat import extract_document_pages

    job_id = request.path_params.get("job_id", "")
    output_id = request.path_params.get("output_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Phiên tài liệu không tồn tại."}, status_code=404)
    if not _HEX_ID_RE.match(output_id):
        return JSONResponse({"error": "Mã tệp đầu ra không hợp lệ."}, status_code=400)

    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Phiên tài liệu không còn khả dụng."}, status_code=404)

    try:
        with record.lock:
            output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            if output is None:
                return JSONResponse({"error": "Không tìm thấy tệp kết quả."}, status_code=404)
            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)
            if staged_file.suffix.casefold() not in {".pdf", ".docx"}:
                return JSONResponse({"error": "Chỉ trích xuất chữ cho tệp PDF và Word (.docx)."}, status_code=400)
            doc_name = record.edited_names.get(output.output_id) or output.final_name
            cached_pages = record.doc_pages_cache.get(output.output_id)

        if cached_pages is None:
            pages = await run_in_threadpool(extract_document_pages, staged_file)
            with record.lock:
                record.doc_pages_cache[output.output_id] = pages
        else:
            pages = cached_pages
    finally:
        _store.release_lease(record)

    full_text = "\n\n".join(
        f"--- Trang {p.page_num} ---\n{p.text}" if len(pages) > 1 else p.text for p in pages
    ).strip()

    if request.query_params.get("download", "").strip() in {"1", "true", "yes"}:
        stem = Path(doc_name).stem or "tai-lieu"
        return Response(
            content=full_text.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": build_content_disposition("attachment", f"{stem}.txt"),
                "Cache-Control": "no-store",
            },
        )

    return JSONResponse(
        {"text": full_text, "page_count": len(pages), "has_text": bool(full_text)},
        headers={"Cache-Control": "no-store"},
    )


class _LocalFileAdapter:
    """Safe file-like adapter for server-side job chaining / merging without FD leaks."""

    def __init__(self, path: Path, name: str) -> None:
        self._fh = path.open("rb")
        try:
            self.name = name
            self.size = path.stat().st_size
        except BaseException:
            self._fh.close()
            raise

    def read(self, n: int = -1) -> bytes:
        return self._fh.read(n)

    def close(self) -> None:
        self._fh.close()


async def api_chain_job(request: Request) -> Response:
    """Start a follow-up conversion directly from an existing output (zero re-upload!)."""
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    current_user = getattr(request.state, "user", None)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để thực hiện thao tác nối tiếp."},
            status_code=401,
        )
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Lô chuyển đổi không tồn tại."}, status_code=404)

    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_up, retry_after = _get_upload_limiter().check_and_record(limiter_key)
    if not ok_up:
        return JSONResponse(
            {"error": f"Bạn gửi quá nhiều lượt xử lý liên tiếp. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu yêu cầu không hợp lệ."}, status_code=400)

    output_id = str(body.get("output_id") or "").strip()
    target_format = str(body.get("target_format") or "pdf").strip().lower()
    pdf_operation = str(body.get("pdf_operation") or "auto").strip().lower()
    compress_level = str(body.get("compress_level") or "balanced").strip().lower()
    word_mode = str(body.get("word_mode") or "layout").strip().lower()
    page_ranges = str(body.get("page_ranges") or "").strip()
    try:
        rotation = int(body.get("rotation") or 0)
    except (TypeError, ValueError):
        rotation = 0
    split_each_page = bool(body.get("split_each_page", False))
    image_format = str(body.get("image_format") or "png").strip().lower()
    pdf_password = str(body.get("pdf_password") or "")[:100]
    watermark_text = str(body.get("watermark_text") or "").strip()[:80]
    add_page_numbers = bool(body.get("add_page_numbers", False))

    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Lô nguồn không còn khả dụng."}, status_code=404)

    from .batch import create_batch_job
    from .staging import cleanup_batch_staging

    try:
        with record.lock:
            if record.status != "review" or not record.job.outputs:
                return JSONResponse({"error": "Lô nguồn chưa sẵn sàng."}, status_code=409)
            if output_id:
                if not _HEX_ID_RE.match(output_id):
                    return JSONResponse({"error": "Mã tệp đầu ra không hợp lệ."}, status_code=400)
                output = next((o for o in record.job.outputs if o.output_id == output_id), None)
            else:
                output = record.job.outputs[0]
            if output is None:
                return JSONResponse({"error": "Không tìm thấy tệp kết quả."}, status_code=404)
            staged_file = _safe_staged_output_path(record.job, output)
            if staged_file is None:
                return JSONResponse({"error": "Tệp tạm không còn khả dụng."}, status_code=404)
            source_name = record.edited_names.get(output.output_id) or output.final_name

        adapter = _LocalFileAdapter(staged_file, source_name)
        try:
            new_job = await run_in_threadpool(
                lambda: create_batch_job(
                    [adapter],
                    None,
                    target_format=target_format,
                    word_mode=word_mode,
                    pdf_operation=pdf_operation,
                    compress_level=compress_level,
                    page_ranges=page_ranges,
                    rotation=rotation,
                    split_each_page=split_each_page,
                    image_format=image_format,
                    pdf_password=pdf_password,
                    watermark_text=watermark_text,
                    add_page_numbers=add_page_numbers,
                )
            )
        finally:
            adapter.close()
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc) or "Không thể đọc tệp nguồn."}, status_code=400)
    finally:
        _store.release_lease(record)

    now = time.monotonic()
    new_record = JobRecord(
        job=new_job,
        created_mono=now,
        last_accessed=now,
        user_id=current_user.id if current_user is not None else None,
        status="queued",
    )
    if not _store.put(new_record):
        await run_in_threadpool(cleanup_batch_staging, new_job.staging_dir)
        new_job.staging_dir = None
        return JSONResponse(
            {"error": "Máy chủ đang xử lý tối đa số lô đồng thời. Vui lòng thử lại sau ít giây."},
            status_code=429,
        )
    try:
        _get_convert_executor().submit(_run_conversion_worker, new_record)
    except Exception:
        _store.pop(new_job.batch_id)
        return JSONResponse({"error": "Không thể khởi chạy tác vụ tiếp nối."}, status_code=503)

    return JSONResponse(
        _serialize_job(new_record), status_code=202, headers={"Cache-Control": "no-store"}
    )


async def api_merge_job_outputs(request: Request) -> Response:
    """Merge 2+ converted PDF outputs from an existing completed batch job into 1 single PDF (zero re-upload)."""
    sec = await run_in_threadpool(_get_auth_service().get_security_settings)
    current_user = getattr(request.state, "user", None)
    if sec.get("require_auth") and current_user is None:
        return JSONResponse(
            {"error": "Vui lòng đăng nhập để thực hiện thao tác này."}, status_code=401
        )

    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None or record is None:
        return err or JSONResponse({"error": "Phiên tài liệu không tồn tại."}, status_code=404)

    limiter_key = f"u:{current_user.id}" if current_user is not None else f"ip:{_get_client_ip(request)}"
    ok_up, retry_after = _get_upload_limiter().check_and_record(limiter_key)
    if not ok_up:
        return JSONResponse(
            {"error": f"Bạn gửi quá nhiều lượt xử lý liên tiếp. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        body = {}

    requested_ids = body.get("output_ids") if isinstance(body.get("output_ids"), list) else []
    merged_name = str(body.get("merged_name") or "Tai-lieu-gop.pdf").strip() or "Tai-lieu-gop.pdf"

    if not _store.acquire_lease(record):
        return JSONResponse({"error": "Phiên tài liệu không còn khả dụng."}, status_code=404)

    from .batch import create_batch_job
    from .staging import cleanup_batch_staging

    staged_inputs: list[tuple[Path, str]] = []
    adapters: list[_LocalFileAdapter] = []
    try:
        with record.lock:
            if record.status != "review" or not record.job.outputs:
                return JSONResponse({"error": "Lô nguồn chưa sẵn sàng."}, status_code=409)
            by_id = {o.output_id: o for o in record.job.outputs}
            if requested_ids:
                dedup_outputs = []
                seen_oids: set[str] = set()
                for raw_oid in requested_ids:
                    oid = str(raw_oid or "").strip()
                    if oid in by_id and oid not in seen_oids:
                        seen_oids.add(oid)
                        dedup_outputs.append(by_id[oid])
                target_outputs = dedup_outputs
            else:
                target_outputs = list(record.job.outputs)
            for out in target_outputs:
                sp = _safe_staged_output_path(record.job, out)
                if sp is not None and sp.suffix.casefold() == ".pdf":
                    staged_inputs.append((sp, record.edited_names.get(out.output_id) or out.final_name))
            if len(staged_inputs) < 2:
                return JSONResponse(
                    {"error": "Cần chọn ít nhất 2 tệp PDF kết quả để ghép thành 1 tệp."},
                    status_code=400,
                )
            if len(staged_inputs) > _MAX_FILES:
                return JSONResponse(
                    {"error": f"Mỗi lần ghép hỗ trợ tối đa {_MAX_FILES} tệp PDF."},
                    status_code=400,
                )

        for p, nm in staged_inputs:
            adapters.append(_LocalFileAdapter(p, nm))
        new_job = await run_in_threadpool(
            lambda: create_batch_job(
                adapters,
                None,
                target_format="pdf",
                pdf_operation="merge_pdf",
                merged_pdf_name=merged_name,
            )
        )
    except (ValueError, OSError) as exc:
        return JSONResponse({"error": str(exc) or "Không thể đọc tệp tạm để ghép PDF."}, status_code=400)
    finally:
        for ad in adapters:
            try:
                ad.close()
            except Exception:
                pass
        _store.release_lease(record)

    now = time.monotonic()
    new_record = JobRecord(
        job=new_job,
        created_mono=now,
        last_accessed=now,
        user_id=current_user.id if current_user is not None else None,
        status="queued",
    )
    if not _store.put(new_record):
        await run_in_threadpool(cleanup_batch_staging, new_job.staging_dir)
        new_job.staging_dir = None
        return JSONResponse(
            {"error": "Máy chủ đang xử lý tối đa số lô đồng thời. Vui lòng thử lại sau ít giây."},
            status_code=429,
        )
    try:
        _get_convert_executor().submit(_run_conversion_worker, new_record)
    except Exception:
        _store.pop(new_job.batch_id)
        return JSONResponse({"error": "Không thể khởi chạy tác vụ ghép PDF."}, status_code=503)

    return JSONResponse(
        _serialize_job(new_record), status_code=202, headers={"Cache-Control": "no-store"}
    )


async def api_delete_job(request: Request) -> Response:
    job_id = request.path_params.get("job_id", "")
    record, err = _get_authorized_job(request, job_id)
    if err is not None:
        if err.status_code == 404:
            return JSONResponse({"ok": True, "removed": False}, headers={"Cache-Control": "no-store"})
        return err
    removed = await run_in_threadpool(_store.cancel_or_pop, job_id)
    return JSONResponse({"ok": True, "removed": bool(removed)}, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------
# Authentication, Account & Role-Based Authorization (RBAC) Controllers
# ---------------------------------------------------------------------------


def _require_auth(request: Request) -> tuple[Any, Response | None]:
    user = getattr(request.state, "user", None)
    if user is None:
        return None, JSONResponse(
            {"error": "Vui lòng đăng nhập để truy cập chức năng này."}, status_code=401
        )
    return user, None


def _require_role(request: Request, required_role: str) -> tuple[Any, Response | None]:
    user, err = _require_auth(request)
    if err is not None:
        return None, err
    if user.role != required_role:
        return None, JSONResponse(
            {"error": "Bạn không có quyền truy cập khu vực Quản trị (403 Forbidden)."},
            status_code=403,
        )
    return user, None


async def api_auth_me(request: Request) -> Response:
    user = getattr(request.state, "user", None)
    return JSONResponse(
        {
            "authenticated": user is not None,
            "user": user.to_dict() if user is not None else None,
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_auth_register(request: Request) -> Response:
    auth_svc = _get_auth_service()
    sec = await run_in_threadpool(auth_svc.get_security_settings)
    if not sec.get("allow_registration", True):
        return JSONResponse(
            {"error": "Quản trị viên hiện đang tạm đóng chức năng tự đăng ký tài khoản mới."},
            status_code=403,
        )

    client_ip = _get_client_ip(request)
    ok_reg, retry_after = _get_register_limiter().check_and_record(f"reg:{client_ip}")
    if not ok_reg:
        return JSONResponse(
            {"error": f"Bạn đăng ký quá nhiều lần. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu đăng ký không hợp lệ."}, status_code=400)

    from .auth import RegisterInputModel, ValidationError

    try:
        dto = RegisterInputModel.from_dict(body)
        user_vm, token, ttl = await run_in_threadpool(auth_svc.register, dto)
    except ValidationError as exc:
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=400
        )

    resp = JSONResponse(
        {"authenticated": True, "user": user_vm.to_dict()},
        status_code=201,
        headers={"Cache-Control": "no-store"},
    )
    _set_auth_cookie(resp, request, token, ttl)
    return resp


async def api_auth_login(request: Request) -> Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu đăng nhập không hợp lệ."}, status_code=400)

    from .auth import LoginInputModel, ValidationError

    client_ip = _get_client_ip(request)
    try:
        dto = LoginInputModel.from_dict(body)
        auth_svc = _get_auth_service()
        user_vm, token, ttl = await run_in_threadpool(auth_svc.login, dto, client_ip)
    except ValidationError as exc:
        low = str(exc).lower()
        status = 429 if "quá nhiều lần" in low else (403 if "tạm khóa" in low else 401)
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=status
        )

    resp = JSONResponse(
        {"authenticated": True, "user": user_vm.to_dict()},
        status_code=200,
        headers={"Cache-Control": "no-store"},
    )
    _set_auth_cookie(resp, request, token, ttl)
    return resp


async def api_auth_logout(request: Request) -> Response:
    resp = JSONResponse({"ok": True, "authenticated": False}, headers={"Cache-Control": "no-store"})
    _clear_auth_cookie(resp, request)
    return resp


async def api_auth_send_otp(request: Request) -> Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu yêu cầu mã OTP không hợp lệ."}, status_code=400)

    email = str(body.get("email") or "").strip().lower()
    purpose = str(body.get("purpose") or "register").strip().lower()

    auth_svc = _get_auth_service()
    if purpose == "register":
        sec = await run_in_threadpool(auth_svc.get_security_settings)
        if not sec.get("allow_registration", True):
            return JSONResponse(
                {"error": "Quản trị viên hiện đang tạm đóng chức năng tự đăng ký tài khoản mới."},
                status_code=403,
            )

    client_ip = _get_client_ip(request)
    ok_otp, retry_after = _get_otp_limiter().check_and_record(f"otp:{client_ip}")
    if not ok_otp:
        return JSONResponse(
            {"error": f"Bạn yêu cầu gửi mã OTP quá nhiều lần. Vui lòng thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    from .auth import ValidationError
    from .mailer import MailDeliveryError

    try:
        result = await run_in_threadpool(auth_svc.request_email_otp, email, purpose)
    except ValidationError as exc:
        status = 429 if "đợi" in str(exc).lower() else 400
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=status
        )
    except MailDeliveryError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)

    return JSONResponse(result, status_code=200, headers={"Cache-Control": "no-store"})


async def api_auth_forgot_reset(request: Request) -> Response:
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu đặt lại mật khẩu không hợp lệ."}, status_code=400)

    from .auth import ForgotResetInputModel, ValidationError

    try:
        dto = ForgotResetInputModel.from_dict(body)
        auth_svc = _get_auth_service()
        await run_in_threadpool(auth_svc.reset_password_with_otp, dto)
    except ValidationError as exc:
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=400
        )

    return JSONResponse(
        {"ok": True, "message": "Đã đặt lại mật khẩu thành công! Bạn có thể đăng nhập ngay bây giờ."},
        status_code=200,
        headers={"Cache-Control": "no-store"},
    )


async def api_account_change_password(request: Request) -> Response:
    user, err = _require_auth(request)
    if err is not None:
        return err
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu không hợp lệ."}, status_code=400)

    from .auth import ChangePasswordInputModel, ValidationError

    try:
        dto = ChangePasswordInputModel.from_dict(body)
        auth_svc = _get_auth_service()
        new_token, new_ttl = await run_in_threadpool(auth_svc.change_password, user.id, dto)
    except ValidationError as exc:
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=400
        )

    resp = JSONResponse(
        {
            "ok": True,
            "message": "Đã cập nhật mật khẩu thành công (các thiết bị cũ đã được đăng xuất).",
        },
        headers={"Cache-Control": "no-store"},
    )
    _set_auth_cookie(resp, request, new_token, new_ttl)
    return resp


async def api_account_history(request: Request) -> Response:
    user, err = _require_auth(request)
    if err is not None:
        return err
    auth_svc = _get_auth_service()
    rows = await run_in_threadpool(auth_svc.repo.list_history, user.id, 50)
    enriched: list[dict[str, Any]] = []
    for r in rows:
        item = r.to_dict()
        rec = _store.peek(r.job_id)
        item["can_reopen"] = bool(rec is not None and rec.status == "review")
        enriched.append(item)
    return JSONResponse(
        {"items": enriched},
        headers={"Cache-Control": "no-store"},
    )


async def api_account_delete_history(request: Request) -> Response:
    user, err = _require_auth(request)
    if err is not None:
        return err
    try:
        hid = int(request.path_params.get("history_id", "0"))
    except ValueError:
        return JSONResponse({"error": "Mã lịch sử không hợp lệ."}, status_code=400)
    auth_svc = _get_auth_service()
    deleted = await run_in_threadpool(auth_svc.repo.delete_history_item, user.id, hid)
    return JSONResponse({"ok": True, "deleted": deleted}, headers={"Cache-Control": "no-store"})


async def api_account_clear_history(request: Request) -> Response:
    user, err = _require_auth(request)
    if err is not None:
        return err
    auth_svc = _get_auth_service()
    deleted_count = await run_in_threadpool(auth_svc.repo.clear_user_history, user.id)
    return JSONResponse(
        {"ok": True, "deleted_count": deleted_count},
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_list_users(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    from .auth import UserViewModel

    auth_svc = _get_auth_service()
    users = await run_in_threadpool(auth_svc.repo.list_users)

    def _serialize_users():
        out = []
        any_default = False
        for u in users:
            d = UserViewModel.from_entity(u).to_dict()
            is_def = auth_svc.is_entity_using_default_admin_password(u)
            d["using_default_password"] = bool(is_def)
            if is_def:
                any_default = True
            out.append(d)
        return out, any_default

    users_payload, any_default_pw = await run_in_threadpool(_serialize_users)
    return JSONResponse(
        {
            "users": users_payload,
            "using_default_password": bool(any_default_pw),
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_db_backup(request: Request) -> Response:
    """Create a consistent online SQLite snapshot and stream it as a downloadable .db file."""
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)

    ok_bk, retry_after = _get_upload_limiter().check_and_record(f"bk:{admin.id}")
    if not ok_bk:
        return JSONResponse(
            {"error": f"Bạn sao lưu quá nhiều lần liên tiếp. Thử lại sau {retry_after} giây."},
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    auth_svc = _get_auth_service()
    tmp_fd, tmp_name = tempfile.mkstemp(prefix="autosuite-backup-", suffix=".db")
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        await run_in_threadpool(auth_svc.repo.backup_to_file, tmp_path)
        size_bytes = tmp_path.stat().st_size
        await run_in_threadpool(
            auth_svc.repo.add_audit_log,
            admin.id,
            admin.username,
            "db_backup",
            "autosuite.db",
            f"Tải bản sao lưu DB ({size_bytes} bytes)",
        )
        stamp = time.strftime("%Y%m%d-%H%M")
        dl_name = f"autosuite-backup-{stamp}.db"
        return FileResponse(
            tmp_path,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": build_content_disposition("attachment", dl_name),
                "Cache-Control": "no-store",
            },
            background=BackgroundTask(_safe_unlink, tmp_path),
        )
    except Exception:
        _safe_unlink(tmp_path)
        return JSONResponse({"error": "Không thể tạo bản sao lưu database lúc này."}, status_code=500)


async def api_admin_create_user(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Dữ liệu tạo tài khoản không hợp lệ."}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Dữ liệu tạo tài khoản không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        created = await run_in_threadpool(auth_svc.admin_create_user, admin.id, body)
    except ValidationError as exc:
        return JSONResponse(
            {"error": str(exc), "field_errors": exc.field_errors}, status_code=400
        )

    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "create_user",
        created.username,
        f"Tạo tài khoản {created.role} ({created.email})",
    )
    return JSONResponse(
        {"ok": True, "user": created.to_dict()},
        status_code=201,
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_stats(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    from .converter import find_libreoffice
    from .doc_chat import detect_chat_backend
    from .ocr import find_ocrmypdf, find_tesseract
    from .validation import ensure_heif_support

    auth_svc = _get_auth_service()
    db_stats = await run_in_threadpool(auth_svc.repo.get_dashboard_stats)
    sec = await run_in_threadpool(auth_svc.get_security_settings)
    await run_in_threadpool(_sync_cloud_ai_runtime)
    chat_info = await run_in_threadpool(detect_chat_backend)
    with _store._lock:
        active_jobs = len(_store._jobs)
        running_jobs = sum(1 for r in _store._jobs.values() if r.worker_active or r.status in {"queued", "converting"})

    return JSONResponse(
        {
            **db_stats,
            "active_staged_jobs": active_jobs,
            "running_jobs": running_jobs,
            "ram_mb": _process_rss_mb(),
            "libreoffice_ready": bool(find_libreoffice()),
            "ocr_ready": bool(find_ocrmypdf() and find_tesseract()),
            "heic_ready": bool(ensure_heif_support()),
            "ollama_running": bool(chat_info.get("ollama_running")),
            "ollama_model": chat_info.get("preferred_ollama_model") or "",
            "cloud_ai_configured": bool(chat_info.get("openai_ready")),
            "tunnel_host": _active_tunnel_host(),
            "settings": sec,
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_update_settings(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu cài đặt không hợp lệ."}, status_code=400)

    req_auth = body.get("require_auth")
    allow_reg = body.get("allow_registration")
    req_otp = body.get("require_email_otp")
    auth_svc = _get_auth_service()
    updated = await run_in_threadpool(
        lambda: auth_svc.update_security_settings(
            require_auth=bool(req_auth) if req_auth is not None else None,
            allow_registration=bool(allow_reg) if allow_reg is not None else None,
            require_email_otp=bool(req_otp) if req_otp is not None else None,
        )
    )
    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "update_settings",
        "security",
        f"require_auth={updated['require_auth']}, allow_reg={updated['allow_registration']}, otp={updated['require_email_otp']}",
    )
    return JSONResponse({"ok": True, "settings": updated}, headers={"Cache-Control": "no-store"})


async def api_admin_audit_logs(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    auth_svc = _get_auth_service()
    items = await run_in_threadpool(auth_svc.repo.list_audit_logs, 40)
    return JSONResponse({"items": items}, headers={"Cache-Control": "no-store"})


async def api_admin_get_smtp(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    auth_svc = _get_auth_service()
    cfg = await run_in_threadpool(auth_svc.get_smtp_config)
    sec = await run_in_threadpool(auth_svc.get_security_settings)
    return JSONResponse(
        {
            **cfg.to_safe_dict(),
            "require_email_otp": bool(sec.get("require_email_otp", False)),
            "email_otp_required": bool(sec.get("email_otp_required", False)),
        },
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_update_smtp(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu cấu hình Gmail SMTP không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        updated = await run_in_threadpool(
            lambda: auth_svc.update_smtp_config(
                host=str(body["host"]) if "host" in body and body["host"] is not None else None,
                port=body.get("port") if "port" in body and body["port"] not in (None, "") else None,
                username=str(body["username"]) if "username" in body and body["username"] is not None else None,
                password=str(body["password"]) if "password" in body and body["password"] is not None else None,
                from_name=str(body["from_name"]) if "from_name" in body and body["from_name"] is not None else None,
                require_email_otp=(
                    bool(body["require_email_otp"])
                    if "require_email_otp" in body and body["require_email_otp"] is not None
                    else None
                ),
            )
        )
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "update_smtp",
        updated.get("username") or "smtp",
        f"configured={updated.get('configured')}, host={updated.get('host')}:{updated.get('port')}",
    )
    return JSONResponse({"ok": True, "smtp": updated}, headers={"Cache-Control": "no-store"})


async def api_admin_test_smtp(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    to_email = ""
    try:
        raw = await request.body()
        if raw:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict):
                to_email = str(parsed.get("to_email") or "").strip().lower()
    except Exception:
        pass

    from .auth import _EMAIL_RE
    from .mailer import MailDeliveryError, send_test_email

    auth_svc = _get_auth_service()
    cfg = await run_in_threadpool(auth_svc.get_smtp_config)
    target = to_email or cfg.username or admin.email
    if not target or len(target) > 120 or not _EMAIL_RE.match(target):
        return JSONResponse({"error": "Vui lòng nhập địa chỉ email nhận thử nghiệm hợp lệ."}, status_code=400)
    try:
        await run_in_threadpool(send_test_email, cfg, target)
    except MailDeliveryError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    return JSONResponse(
        {"ok": True, "message": f"Đã gửi email thử nghiệm thành công tới {target}!"},
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_get_ai(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    auth_svc = _get_auth_service()
    cfg = await run_in_threadpool(auth_svc.get_ai_config_safe)
    return JSONResponse(cfg, headers={"Cache-Control": "no-store"})


async def api_admin_update_ai(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid body")
    except Exception:
        return JSONResponse({"error": "Dữ liệu cấu hình Trợ lý AI không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        updated = await run_in_threadpool(
            lambda: auth_svc.update_ai_config(
                api_key=str(body["api_key"]) if "api_key" in body and body["api_key"] is not None else None,
                base_url=str(body["base_url"]) if "base_url" in body and body["base_url"] is not None else None,
                model=str(body["model"]) if "model" in body and body["model"] is not None else None,
            )
        )
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    await run_in_threadpool(_sync_cloud_ai_runtime)
    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "update_ai",
        updated.get("model") or "cloud_ai",
        f"configured={updated.get('configured')}, source={updated.get('source')}",
    )
    return JSONResponse({"ok": True, "ai": updated}, headers={"Cache-Control": "no-store"})


async def api_admin_test_ai(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    from .doc_chat import test_cloud_ai_connection

    auth_svc = _get_auth_service()
    creds = await run_in_threadpool(auth_svc.get_ai_runtime_credentials)
    if not creds.get("api_key"):
        return JSONResponse(
            {"error": "Chưa cấu hình API Key. Hãy dán API Key và bấm Lưu trước khi kiểm tra."},
            status_code=400,
        )
    try:
        msg = await run_in_threadpool(
            lambda: test_cloud_ai_connection(
                api_key=creds["api_key"],
                base_url=creds["base_url"],
                model=creds["model"],
            )
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "message": msg}, headers={"Cache-Control": "no-store"})


async def api_admin_update_status(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        target_id = int(request.path_params.get("user_id", "0"))
        body = await request.json()
        if not isinstance(body, dict) or "is_disabled" not in body:
            raise ValueError("Missing is_disabled")
        disabled = bool(body["is_disabled"])
    except Exception:
        return JSONResponse({"error": "Dữ liệu khóa/mở tài khoản không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        updated = await run_in_threadpool(auth_svc.set_user_disabled, admin.id, target_id, disabled)
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except LookupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)

    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "lock_user" if disabled else "unlock_user",
        updated.username,
        "Tạm khóa tài khoản" if disabled else "Mở khóa tài khoản",
    )
    return JSONResponse({"ok": True, "user": updated.to_dict()}, headers={"Cache-Control": "no-store"})


async def api_admin_reset_password(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None or admin is None:
        return err or JSONResponse({"error": "Không có quyền truy cập."}, status_code=403)
    try:
        target_id = int(request.path_params.get("user_id", "0"))
    except ValueError:
        return JSONResponse({"error": "Mã người dùng không hợp lệ."}, status_code=400)
    custom_pw: str | None = None
    try:
        raw = await request.body()
        if raw:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict) and parsed.get("new_password"):
                custom_pw = str(parsed["new_password"])
    except Exception:
        pass

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        temp_pw = await run_in_threadpool(
            auth_svc.admin_reset_password, admin.id, target_id, custom_pw
        )
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except LookupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)

    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "reset_password",
        f"user#{target_id}",
        "Cấp mật khẩu tạm & đăng xuất phiên cũ",
    )
    return JSONResponse(
        {"ok": True, "temporary_password": temp_pw},
        headers={"Cache-Control": "no-store"},
    )


async def api_admin_update_role(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None:
        return err
    try:
        target_id = int(request.path_params.get("user_id", "0"))
        body = await request.json()
        new_role = str(body.get("role") or "").strip()
    except Exception:
        return JSONResponse({"error": "Dữ liệu không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        updated = await run_in_threadpool(auth_svc.set_user_role, admin.id, target_id, new_role)
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except LookupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)

    await run_in_threadpool(
        auth_svc.repo.add_audit_log,
        admin.id,
        admin.username,
        "update_role",
        updated.username,
        f"Đổi vai trò sang {new_role}",
    )
    return JSONResponse({"user": updated.to_dict()}, headers={"Cache-Control": "no-store"})


async def api_admin_delete_user(request: Request) -> Response:
    admin, err = _require_role(request, "Admin")
    if err is not None:
        return err
    try:
        target_id = int(request.path_params.get("user_id", "0"))
    except ValueError:
        return JSONResponse({"error": "Mã người dùng không hợp lệ."}, status_code=400)

    from .auth import ValidationError

    auth_svc = _get_auth_service()
    try:
        deleted = await run_in_threadpool(auth_svc.delete_user, admin.id, target_id)
    except ValidationError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except LookupError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)

    if deleted:
        await run_in_threadpool(
            auth_svc.repo.add_audit_log,
            admin.id,
            admin.username,
            "delete_user",
            f"user#{target_id}",
            "Xóa tài khoản vĩnh viễn",
        )
    return JSONResponse({"ok": True, "deleted": deleted}, headers={"Cache-Control": "no-store"})


routes = [
    Route("/", endpoint=index_page, methods=["GET"]),
    Route("/api/health", endpoint=health_check, methods=["GET"]),
    Route("/_stcore/health", endpoint=health_check, methods=["GET"]),
    Route("/api/capabilities", endpoint=api_capabilities, methods=["GET"]),
    Route("/api/auth/me", endpoint=api_auth_me, methods=["GET"]),
    Route("/api/auth/register", endpoint=api_auth_register, methods=["POST"]),
    Route("/api/auth/login", endpoint=api_auth_login, methods=["POST"]),
    Route("/api/auth/logout", endpoint=api_auth_logout, methods=["POST"]),
    Route("/api/auth/otp/send", endpoint=api_auth_send_otp, methods=["POST"]),
    Route("/api/auth/forgot-password/reset", endpoint=api_auth_forgot_reset, methods=["POST"]),
    Route("/api/account/password", endpoint=api_account_change_password, methods=["POST"]),
    Route("/api/account/history", endpoint=api_account_history, methods=["GET"]),
    Route("/api/account/history", endpoint=api_account_clear_history, methods=["DELETE"]),
    Route("/api/account/history/{history_id}", endpoint=api_account_delete_history, methods=["DELETE"]),
    Route("/api/admin/stats", endpoint=api_admin_stats, methods=["GET"]),
    Route("/api/admin/audit-logs", endpoint=api_admin_audit_logs, methods=["GET"]),
    Route("/api/admin/db-backup", endpoint=api_admin_db_backup, methods=["GET"]),
    Route("/api/admin/settings", endpoint=api_admin_update_settings, methods=["PATCH"]),
    Route("/api/admin/smtp", endpoint=api_admin_get_smtp, methods=["GET"]),
    Route("/api/admin/smtp", endpoint=api_admin_update_smtp, methods=["PATCH"]),
    Route("/api/admin/smtp/test", endpoint=api_admin_test_smtp, methods=["POST"]),
    Route("/api/admin/ai", endpoint=api_admin_get_ai, methods=["GET"]),
    Route("/api/admin/ai", endpoint=api_admin_update_ai, methods=["PATCH"]),
    Route("/api/admin/ai/test", endpoint=api_admin_test_ai, methods=["POST"]),
    Route("/api/admin/users", endpoint=api_admin_list_users, methods=["GET"]),
    Route("/api/admin/users", endpoint=api_admin_create_user, methods=["POST"]),
    Route("/api/admin/users/{user_id}/role", endpoint=api_admin_update_role, methods=["PATCH"]),
    Route("/api/admin/users/{user_id}/status", endpoint=api_admin_update_status, methods=["PATCH"]),
    Route(
        "/api/admin/users/{user_id}/reset-password",
        endpoint=api_admin_reset_password,
        methods=["POST"],
    ),
    Route("/api/admin/users/{user_id}", endpoint=api_admin_delete_user, methods=["DELETE"]),
    Route("/api/jobs", endpoint=api_create_job, methods=["POST"]),
    Route("/api/pdf/thumbnails", endpoint=api_pdf_thumbnails, methods=["POST"]),
    Route("/api/jobs/{job_id}", endpoint=api_get_job, methods=["GET"]),
    Route("/api/jobs/{job_id}", endpoint=api_delete_job, methods=["DELETE"]),
    Route("/api/jobs/{job_id}/chain", endpoint=api_chain_job, methods=["POST"]),
    Route("/api/jobs/{job_id}/merge-outputs", endpoint=api_merge_job_outputs, methods=["POST"]),
    Route("/api/jobs/{job_id}/events", endpoint=api_job_events, methods=["GET"]),
    Route("/api/jobs/{job_id}/outputs", endpoint=api_update_outputs, methods=["PATCH"]),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/text",
        endpoint=api_output_text,
        methods=["GET"],
    ),
    Route("/api/jobs/{job_id}/download", endpoint=api_download_single, methods=["GET"]),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/download",
        endpoint=api_download_single,
        methods=["GET"],
    ),
    Route("/api/jobs/{job_id}/download-zip", endpoint=api_download_zip, methods=["GET"]),
    Route("/api/jobs/{job_id}/download-all.zip", endpoint=api_download_zip, methods=["GET"]),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/view",
        endpoint=api_view_output_inline,
        methods=["GET"],
    ),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/preview",
        endpoint=api_view_output_inline,
        methods=["GET"],
    ),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/preview-blocks",
        endpoint=api_preview_blocks,
        methods=["GET"],
    ),
    Route(
        "/api/jobs/{job_id}/outputs/{output_id}/media/{media_name}",
        endpoint=api_docx_media,
        methods=["GET"],
    ),
    Route("/api/jobs/{job_id}/report.{fmt}", endpoint=api_job_report, methods=["GET"]),
    Route("/api/ai/models", endpoint=api_ai_models, methods=["GET"]),
    Route("/api/jobs/{job_id}/ai-classify", endpoint=api_ai_classify, methods=["POST"]),
    Route("/api/chat/status", endpoint=api_chat_status, methods=["GET"]),
    Route("/api/chat/upload", endpoint=api_chat_upload, methods=["POST"]),
    Route("/api/chat/assistant", endpoint=api_chat_assistant, methods=["POST"]),
    Route("/api/jobs/{job_id}/chat", endpoint=api_job_chat, methods=["POST"]),
    Mount("/static", app=StaticFiles(directory=str(STATIC_DIR), check_dir=False), name="static"),
]

async def _api_unhandled_exception(request: Request, _exc: Exception) -> Response:
    """Return sanitized JSON 500 on /api/* endpoints instead of plain-text tracebacks."""
    if request.url.path.startswith("/api/"):
        return _apply_security_headers(
            JSONResponse(
                {"error": "Máy chủ gặp sự cố tạm thời khi xử lý yêu cầu. Vui lòng thử lại."},
                status_code=500,
                headers={"Cache-Control": "no-store"},
            ),
            request,
        )
    return _apply_security_headers(
        PlainTextResponse("Internal Server Error", status_code=500),
        request,
    )


app = Starlette(
    debug=False,
    routes=routes,
    middleware=[
        Middleware(BodySizeLimitMiddleware),
        Middleware(LocalOriginMiddleware),
        Middleware(AuthCookieMiddleware),
    ],
    exception_handlers={Exception: _api_unhandled_exception},
    lifespan=_lifespan,
)
