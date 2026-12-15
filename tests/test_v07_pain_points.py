"""Unit & ASGI integration tests for v0.7 pain-point fixes:
- CF-Connecting-IP real client IP extraction behind loopback proxies
- Admin Dashboard stats, live require_auth / allow_registration toggles, user lock/unlock & Admin create user
- PDF Protect (AES-256), Unlock (wrong vs right password), Watermark & Page Numbers (Vietnamese Unicode)
- Text export endpoint (JSON & .TXT download), Job Chaining (zero re-upload), and History can_reopen
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any
import unittest

from pypdf import PdfReader

from officeflow.auth import AuthRepository, AuthService
from officeflow.converter import ConversionError
from officeflow.models import BatchJob, OutputPdf
from officeflow.pdf_tools import protect_pdf, stamp_pdf, unlock_pdf
import officeflow.webapp as webapp


class _Resp:
    def __init__(self, status: int, headers: dict[str, str], cookies: dict[str, str], body: bytes) -> None:
        self.status_code = status
        self.headers = headers
        self.cookies = cookies
        self.content = body

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


def _asgi(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    client_host: str = "127.0.0.1",
) -> _Resp:
    raw_path, _, qs = path.partition("?")
    payload = body if body is not None else (json.dumps(json_body).encode("utf-8") if json_body is not None else b"")
    body = payload
    hdrs: list[tuple[bytes, bytes]] = [(b"host", b"127.0.0.1:8501")]
    if json_body is not None:
        hdrs.append((b"content-type", b"application/json"))
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        hdrs.append((b"cookie", cookie_str.encode("latin-1")))
    for k, v in (headers or {}).items():
        hdrs.append((k.lower().encode("latin-1"), v.encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": raw_path,
        "raw_path": raw_path.encode("ascii"),
        "query_string": qs.encode("ascii"),
        "headers": hdrs,
        "client": (client_host, 54321),
        "server": ("127.0.0.1", 8501),
    }

    async def _run() -> _Resp:
        sent = False
        done_ev = asyncio.Event()
        status = 500
        resp_hdrs: dict[str, str] = {}
        resp_cookies: dict[str, str] = {}
        chunks: list[bytes] = []

        async def receive() -> dict[str, Any]:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await done_ev.wait()
            return {"type": "http.disconnect"}

        async def send(msg: dict[str, Any]) -> None:
            nonlocal status
            if msg["type"] == "http.response.start":
                status = msg["status"]
                for k, v in msg.get("headers", []):
                    kl = k.decode("latin-1").lower()
                    vs = v.decode("latin-1")
                    resp_hdrs[kl] = vs
                    if kl == "set-cookie":
                        pair = vs.split(";", 1)[0]
                        if "=" in pair:
                            ck, cv = pair.split("=", 1)
                            resp_cookies[ck.strip()] = cv.strip()
            elif msg["type"] == "http.response.body":
                part = msg.get("body", b"")
                if part:
                    chunks.append(part)
                if not msg.get("more_body", False):
                    done_ev.set()

        await webapp.app(scope, receive, send)
        return _Resp(status, resp_hdrs, resp_cookies, b"".join(chunks))

    return asyncio.run(_run())


def _make_pdf(path: Path, texts: list[str]) -> None:
    import pymupdf as fitz

    doc = fitz.open()
    for t in texts:
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((50, 72), t, fontsize=12)
    doc.save(str(path))
    doc.close()


class TestV07PdfTools(unittest.TestCase):
    def test_protect_unlock_and_stamp_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / "source.pdf"
            _make_pdf(src, ["Hop dong AutoSuite trang 1", "Chi tiet dieu khoan trang 2"])

            locked = d / "locked.pdf"
            p_res = protect_pdf(src, locked, password="Secret@2026")
            self.assertEqual(p_res.page_count, 2)
            self.assertTrue(PdfReader(str(locked)).is_encrypted)

            unlocked = d / "unlocked.pdf"
            with self.assertRaises(ConversionError):
                unlock_pdf(locked, unlocked, password="wrong-password")

            u_res = unlock_pdf(locked, unlocked, password="Secret@2026")
            self.assertEqual(u_res.page_count, 2)
            self.assertFalse(PdfReader(str(unlocked)).is_encrypted)

            stamped = d / "stamped.pdf"
            s_res = stamp_pdf(
                unlocked,
                stamped,
                watermark_text="BẢN NHÁP · NỘI BỘ",
                add_page_numbers=True,
            )
            self.assertEqual(s_res.page_count, 2)
            self.assertIn("Đánh số 2 trang", s_res.detail_label)
            import pymupdf as fitz

            with fitz.open(str(stamped)) as check:
                txt1 = check[0].get_text("text").replace("\xa0", " ")
                self.assertIn("Trang 1 / 2", txt1)
                self.assertIn("BẢN NHÁP", txt1)


class TestV07SecurityAdminAndChaining(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_dir = Path(self._tmp.name)
        self._orig_auth = webapp._auth_service
        self._orig_reg_lim = webapp._register_limiter
        self._orig_up_lim = webapp._upload_limiter
        webapp._auth_service = AuthService(repo=AuthRepository(self.tmp_dir / "test_v07.db"))
        webapp._auth_service.ensure_default_admin()
        webapp._register_limiter = None
        webapp._upload_limiter = None

    def tearDown(self) -> None:
        webapp._auth_service = self._orig_auth
        webapp._register_limiter = self._orig_reg_lim
        webapp._upload_limiter = self._orig_up_lim
        self._tmp.cleanup()

    def _login(self, identifier: str, password: str, headers: dict[str, str] | None = None) -> dict[str, str]:
        res = _asgi("POST", "/api/auth/login", json_body={"identifier": identifier, "password": password}, headers=headers)
        self.assertEqual(res.status_code, 200, res.text)
        return res.cookies

    def test_cf_connecting_ip_honored_only_on_loopback(self) -> None:
        class _FakeClient:
            def __init__(self, host: str) -> None:
                self.host = host

        class _FakeReq:
            def __init__(self, peer: str, hdrs: dict[str, str]) -> None:
                self.client = _FakeClient(peer)
                self.headers = hdrs

        self.assertEqual(
            webapp._get_client_ip(_FakeReq("127.0.0.1", {"cf-connecting-ip": "203.0.113.55"})),  # type: ignore[arg-type]
            "203.0.113.55",
        )
        self.assertEqual(
            webapp._get_client_ip(_FakeReq("198.51.100.9", {"cf-connecting-ip": "203.0.113.55"})),  # type: ignore[arg-type]
            "198.51.100.9",
        )

    def test_admin_create_disable_settings_and_stats(self) -> None:
        admin_cookies = self._login("admin", "Admin@123")

        # Admin creates a regular user
        r_create = _asgi(
            "POST",
            "/api/admin/users",
            cookies=admin_cookies,
            json_body={
                "username": "staff01",
                "email": "staff01@autosuite.local",
                "password": "User@123",
                "role": "User",
            },
        )
        self.assertEqual(r_create.status_code, 201, r_create.text)
        staff_id = r_create.json()["user"]["id"]

        # Staff logs in OK, cannot access /api/admin/stats (403)
        staff_cookies = self._login("staff01", "User@123")
        r_forbid = _asgi("GET", "/api/admin/stats", cookies=staff_cookies)
        self.assertEqual(r_forbid.status_code, 403)

        # Admin disables staff01 -> cookie revoked + login blocked (403)
        r_lock = _asgi(
            "PATCH",
            f"/api/admin/users/{staff_id}/status",
            cookies=admin_cookies,
            json_body={"is_disabled": True},
        )
        self.assertEqual(r_lock.status_code, 200)
        self.assertTrue(r_lock.json()["user"]["is_disabled"])

        r_me = _asgi("GET", "/api/auth/me", cookies=staff_cookies)
        self.assertFalse(r_me.json()["authenticated"])
        r_blocked_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "staff01", "password": "User@123"},
        )
        self.assertEqual(r_blocked_login.status_code, 403)

        # Admin closes open registration & requires auth
        r_set = _asgi(
            "PATCH",
            "/api/admin/settings",
            cookies=admin_cookies,
            json_body={"require_auth": True, "allow_registration": False},
        )
        self.assertEqual(r_set.status_code, 200)

        r_reg_closed = _asgi(
            "POST",
            "/api/auth/register",
            json_body={
                "username": "stranger",
                "email": "stranger@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
        )
        self.assertEqual(r_reg_closed.status_code, 403)

        r_guest_job = _asgi("POST", "/api/jobs")
        self.assertEqual(r_guest_job.status_code, 401)

        # Admin stats dashboard returns live metrics
        r_stats = _asgi("GET", "/api/admin/stats", cookies=admin_cookies)
        self.assertEqual(r_stats.status_code, 200)
        st = r_stats.json()
        self.assertEqual(st["total_users"], 2)
        self.assertEqual(st["disabled_users"], 1)
        self.assertTrue(st["settings"]["require_auth"])
        self.assertFalse(st["settings"]["allow_registration"])

    def test_text_export_job_chaining_and_history_reopen(self) -> None:
        admin_cookies = self._login("admin", "Admin@123")
        staging_dir = self.tmp_dir / "stage"
        staging_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = staging_dir / "demo.pdf"
        _make_pdf(pdf_path, ["Doanh thu quy 4 dat 99.000.000 VND."])

        job_id = "d" * 32
        out_id = "e" * 32
        out = OutputPdf(
            output_id=out_id,
            source_id="f" * 32,
            proposed_name="demo.pdf",
            final_name="demo.pdf",
            staging_path=pdf_path,
            page_count=1,
        )
        job = BatchJob(batch_id=job_id, staging_dir=staging_dir, target_format="pdf", outputs=[out])
        now = time.monotonic()
        rec = webapp.JobRecord(
            job=job,
            created_mono=now,
            last_accessed=now,
            user_id=1,
            status="review",
            selected_ids={out_id},
        )
        webapp._store.put(rec)
        webapp._auth_service.repo.add_history(1, job_id, "pdf", 1, "demo.pdf", pdf_path.stat().st_size)

        try:
            # 1. History marks live job as can_reopen=True
            r_hist = _asgi("GET", "/api/account/history", cookies=admin_cookies)
            self.assertEqual(r_hist.status_code, 200)
            self.assertTrue(r_hist.json()["items"][0]["can_reopen"])

            # 2. Text export JSON & .TXT download
            r_txt = _asgi("GET", f"/api/jobs/{job_id}/outputs/{out_id}/text", cookies=admin_cookies)
            self.assertEqual(r_txt.status_code, 200)
            self.assertIn("99.000.000", r_txt.json()["text"])

            r_dl = _asgi("GET", f"/api/jobs/{job_id}/outputs/{out_id}/text?download=1", cookies=admin_cookies)
            self.assertEqual(r_dl.status_code, 200)
            self.assertIn("attachment;", r_dl.headers.get("content-disposition", ""))
            self.assertIn("99.000.000", r_dl.text)

            # 3. Chain output directly into watermark_pdf (zero re-upload!)
            r_chain = _asgi(
                "POST",
                f"/api/jobs/{job_id}/chain",
                cookies=admin_cookies,
                json_body={
                    "output_id": out_id,
                    "target_format": "pdf",
                    "pdf_operation": "watermark_pdf",
                    "watermark_text": "NOI BO",
                    "add_page_numbers": True,
                },
            )
            self.assertEqual(r_chain.status_code, 202, r_chain.text)
            chained_id = r_chain.json()["job_id"]

            # Wait up to 5s for chained job to complete
            deadline = time.monotonic() + 5.0
            snap = None
            while time.monotonic() < deadline:
                g = _asgi("GET", f"/api/jobs/{chained_id}", cookies=admin_cookies)
                snap = g.json()
                if snap["status"] == "review":
                    break
                time.sleep(0.1)
            self.assertIsNotNone(snap)
            self.assertEqual(snap["status"], "review")
            self.assertEqual(len(snap["outputs"]), 1)
            webapp._store.cancel_or_pop(chained_id)
        finally:
            webapp._store.cancel_or_pop(job_id)


if __name__ == "__main__":
    unittest.main()
