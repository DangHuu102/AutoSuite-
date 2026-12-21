"""Tests for v0.9 pain-point fixes:
- require_auth enforced on floating chatbot endpoints (/api/chat/assistant & /api/chat/upload)
- Per-admin using_default_password detection (flags secondary admins too)
- Online SQLite DB backup endpoint (GET /api/admin/db-backup) + audit log
- Zero-dep PPTX & XLSX extraction in floating chatbot
- Batch merge converted PDF outputs (POST /api/jobs/{id}/merge-outputs)
"""

from __future__ import annotations

import gc
import io
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from pypdf import PdfWriter

from officeflow.auth import AuthRepository, AuthService
from officeflow.models import BatchJob, OutputPdf
from officeflow import webapp
from tests.test_v07_pain_points import _asgi


def _make_minimal_pptx_bytes(slide_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                f"<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{slide_text}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld>"
                "</p:sld>"
            ),
        )
    return buf.getvalue()


def _make_minimal_xlsx_bytes(cell_a: str, cell_b: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f"<si><t>{cell_a}</t></si><si><t>{cell_b}</t></si></sst>"
            ),
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1">'
                '<c r="A1" t="s"><v>0</v></c>'
                '<c r="B1" t="s"><v>1</v></c>'
                "</row></sheetData></worksheet>"
            ),
        )
    return buf.getvalue()


def _make_multipart_file(field: str, filename: str, content: bytes, mime: str) -> tuple[bytes, str]:
    boundary = "----V09BoundaryTest"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


class TestV09PainPoints(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_dir = Path(self._tmp.name)
        self._old_auth = webapp._auth_service
        self._old_reg = webapp._register_limiter
        self._old_up = webapp._upload_limiter
        self._old_chat = webapp._chat_limiter
        webapp._auth_service = AuthService(AuthRepository(self.tmp_dir / "v09.db"))
        webapp._auth_service.ensure_default_admin()
        webapp._register_limiter = None
        webapp._upload_limiter = None
        webapp._chat_limiter = None

    def tearDown(self) -> None:
        webapp._auth_service = self._old_auth
        webapp._register_limiter = self._old_reg
        webapp._upload_limiter = self._old_up
        webapp._chat_limiter = self._old_chat
        gc.collect()
        self._tmp.cleanup()

    def test_require_auth_blocks_chat_and_db_backup_and_admin2_warning(self) -> None:
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123"},
        )
        self.assertEqual(r_login.status_code, 200)
        admin_cookies = r_login.cookies

        # Create admin2 with default password Admin@123, while admin changes its own password
        r_a2 = _asgi(
            "POST",
            "/api/admin/users",
            json_body={
                "username": "admin2",
                "email": "admin2@autosuite.local",
                "password": "Admin@123",
                "role": "Admin",
            },
            cookies=admin_cookies,
        )
        self.assertEqual(r_a2.status_code, 201)

        r_chg = _asgi(
            "POST",
            "/api/account/password",
            json_body={
                "current_password": "Admin@123",
                "new_password": "StrongAdminPassword!9",
                "confirm_password": "StrongAdminPassword!9",
            },
            cookies=admin_cookies,
        )
        self.assertEqual(r_chg.status_code, 200)
        admin_cookies = r_chg.cookies

        # GET /api/admin/users must still detect admin2 has default password!
        r_users = _asgi("GET", "/api/admin/users", cookies=admin_cookies)
        self.assertEqual(r_users.status_code, 200)
        payload = r_users.json()
        self.assertTrue(payload["using_default_password"])
        by_name = {u["username"]: u for u in payload["users"]}
        self.assertFalse(by_name["admin"]["using_default_password"])
        self.assertTrue(by_name["admin2"]["using_default_password"])

        # Enable require_auth -> guest blocked on /api/chat/assistant & /api/chat/upload
        r_set = _asgi(
            "PATCH",
            "/api/admin/settings",
            json_body={"require_auth": True},
            cookies=admin_cookies,
        )
        self.assertEqual(r_set.status_code, 200)

        r_guest_chat = _asgi("POST", "/api/chat/assistant", json_body={"message": "Xin chào"})
        self.assertEqual(r_guest_chat.status_code, 401)
        r_guest_up = _asgi("POST", "/api/chat/upload")
        self.assertEqual(r_guest_up.status_code, 401)

        # Signed-in admin can download valid SQLite DB backup
        r_bak = _asgi("GET", "/api/admin/db-backup", cookies=admin_cookies)
        self.assertEqual(r_bak.status_code, 200)
        self.assertTrue(r_bak.content.startswith(b"SQLite format 3\x00"))
        self.assertIn("autosuite-backup-", r_bak.headers.get("content-disposition", ""))

    def test_chat_upload_pptx_and_xlsx_extraction(self) -> None:
        with patch("officeflow.doc_chat.detect_chat_backend", return_value={"ollama_running": False, "openai_ready": False}):
            pptx_bytes = _make_minimal_pptx_bytes("Ke hoach kinh doanh quy 1 nam 2027 dat 99 ty dong")
            body, ctype = _make_multipart_file(
                "file", "ke-hoach.pptx", pptx_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            )
            r_pptx = _asgi("POST", "/api/chat/upload", body=body, headers={"content-type": ctype})
            self.assertEqual(r_pptx.status_code, 200, r_pptx.text)
            doc_id = r_pptx.json()["doc_id"]

            r_ans = _asgi(
                "POST",
                "/api/chat/assistant",
                json_body={"message": "Ke hoach quy 1 dat bao nhieu?", "doc_id": doc_id, "provider": "instant"},
            )
            self.assertEqual(r_ans.status_code, 200, r_ans.text)
            self.assertIn("99 ty", r_ans.text)

            xlsx_bytes = _make_minimal_xlsx_bytes("Nhan vien", "Nguyen Van B - Luong 25000000")
            xbody, xctype = _make_multipart_file(
                "file", "bang-luong.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            r_xlsx = _asgi("POST", "/api/chat/upload", body=xbody, headers={"content-type": xctype})
            self.assertEqual(r_xlsx.status_code, 200, r_xlsx.text)
            xid = r_xlsx.json()["doc_id"]
            r_xans = _asgi(
                "POST",
                "/api/chat/assistant",
                json_body={"message": "Luong Nguyen Van B la bao nhieu?", "doc_id": xid, "provider": "instant"},
            )
            self.assertEqual(r_xans.status_code, 200, r_xans.text)
            self.assertIn("25000000", r_xans.text)

    def test_batch_merge_converted_outputs_zero_reupload(self) -> None:
        staging = self.tmp_dir / "batch-merge-src"
        staging.mkdir(parents=True, exist_ok=True)
        p1 = staging / "doc1.pdf"
        p2 = staging / "doc2.pdf"
        for p in (p1, p2):
            w = PdfWriter()
            w.add_blank_page(width=595, height=842)
            with p.open("wb") as fh:
                w.write(fh)

        bid = "a" * 32
        o1 = "1" * 32
        o2 = "2" * 32
        job = BatchJob(batch_id=bid, staging_dir=staging, target_format="pdf")
        job.outputs = [
            OutputPdf(output_id=o1, source_id="s1", staging_path=p1, proposed_name="doc1.pdf", final_name="doc1.pdf", page_count=1),
            OutputPdf(output_id=o2, source_id="s2", staging_path=p2, proposed_name="doc2.pdf", final_name="doc2.pdf", page_count=1),
        ]
        now = time.monotonic()
        rec = webapp.JobRecord(job=job, created_mono=now, last_accessed=now, status="review")
        webapp._store.put(rec)
        try:
            r_merge = _asgi(
                "POST",
                f"/api/jobs/{bid}/merge-outputs",
                json_body={"output_ids": [o1, o2], "merged_name": "Gop-2-file.pdf"},
            )
            self.assertEqual(r_merge.status_code, 202, r_merge.text)
            new_id = r_merge.json()["job_id"]

            for _ in range(40):
                st = _asgi("GET", f"/api/jobs/{new_id}").json()
                if st["status"] in {"review", "failed"}:
                    break
                time.sleep(0.1)
            self.assertEqual(st["status"], "review")
            self.assertEqual(len(st["outputs"]), 1)
            self.assertEqual(st["outputs"][0]["page_count"], 2)
        finally:
            webapp._store.pop(bid)

    def test_tunnel_ignores_api_trycloudflare_error_url(self) -> None:
        from officeflow import tunnel

        err_line = (
            'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": '
            'context deadline exceeded'
        )
        self.assertIsNone(tunnel._extract_public_trycloudflare_host(err_line))
        ok_line = "|  https://alpha-beta-gamma-delta.trycloudflare.com  |"
        self.assertEqual(
            tunnel._extract_public_trycloudflare_host(ok_line),
            "alpha-beta-gamma-delta.trycloudflare.com",
        )


if __name__ == "__main__":
    unittest.main()
