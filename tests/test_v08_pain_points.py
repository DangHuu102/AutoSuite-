"""Tests for v0.8 pain-point fixes: token_version revocation, encrypted SMTP, audit logs, floating AI chat."""

from __future__ import annotations

import gc
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from officeflow.auth import AuthRepository, AuthService
from officeflow import webapp
from tests.test_v07_pain_points import _asgi


class TestV08SecurityAndAssistant(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / "v08.db"
        self._old_auth = webapp._auth_service
        self._old_reg = webapp._register_limiter
        self._old_up = webapp._upload_limiter
        self._old_chat = webapp._chat_limiter
        webapp._auth_service = AuthService(AuthRepository(self.db_path))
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

    def test_token_version_revokes_old_sessions_on_password_change(self) -> None:
        r_reg = _asgi(
            "POST",
            "/api/auth/register",
            json_body={
                "username": "alice",
                "email": "alice@example.com",
                "password": "Password1!",
                "confirm_password": "Password1!",
            },
        )
        self.assertEqual(r_reg.status_code, 201)
        device_a_cookies = r_reg.cookies

        r_login_b = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "alice", "password": "Password1!"},
        )
        self.assertEqual(r_login_b.status_code, 200)
        device_b_cookies = r_login_b.cookies

        # Device B changes password -> gets fresh token, Device A is immediately revoked!
        r_chg = _asgi(
            "POST",
            "/api/account/password",
            json_body={
                "current_password": "Password1!",
                "new_password": "Password2@",
                "confirm_password": "Password2@",
            },
            cookies=device_b_cookies,
        )
        self.assertEqual(r_chg.status_code, 200, r_chg.text)
        device_b_new_cookies = r_chg.cookies

        me_a = _asgi("GET", "/api/auth/me", cookies=device_a_cookies).json()
        me_b_new = _asgi("GET", "/api/auth/me", cookies=device_b_new_cookies).json()
        self.assertFalse(me_a["authenticated"])
        self.assertTrue(me_b_new["authenticated"])
        self.assertEqual(me_b_new["user"]["username"], "alice")

    def test_smtp_pass_encrypted_at_rest_and_admin_audit_log(self) -> None:
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123"},
        )
        self.assertEqual(r_login.status_code, 200)
        admin_cookies = r_login.cookies

        r_smtp = _asgi(
            "PATCH",
            "/api/admin/smtp",
            json_body={
                "username": "myteam@gmail.com",
                "password": "wxyz abcd efgh ijkl",
                "host": "smtp.gmail.com",
                "port": 587,
            },
            cookies=admin_cookies,
        )
        self.assertEqual(r_smtp.status_code, 200, r_smtp.text)

        # Verify raw DB value is encrypted (NOT plaintext!)
        con = sqlite3.connect(str(self.db_path))
        row = con.execute("SELECT value FROM app_settings WHERE key = 'smtp_pass'").fetchone()
        con.close()
        self.assertIsNotNone(row)
        self.assertTrue(str(row[0]).startswith("enc1$"))
        self.assertNotIn("wxyz", str(row[0]))

        # Verify decrypted config works seamlessly
        cfg = webapp._auth_service.get_smtp_config()
        self.assertEqual(cfg.password, "wxyzabcdefghijkl")

        # Verify Admin Audit Log captured update_smtp
        r_audit = _asgi("GET", "/api/admin/audit-logs", cookies=admin_cookies)
        self.assertEqual(r_audit.status_code, 200)
        items = r_audit.json()["items"]
        self.assertTrue(any(it["action"] == "update_smtp" for it in items))

    def test_floating_ai_chat_guide_and_attached_document(self) -> None:
        # 1) Standalone guide answer (force instant offline mode so test doesn't wait on Ollama)
        with patch("officeflow.doc_chat.detect_chat_backend", return_value={"ollama_running": False, "openai_ready": False}):
            r_help = _asgi(
                "POST",
                "/api/chat/assistant",
                json_body={"message": "Làm sao nén PDF?", "provider": "instant"},
            )
            self.assertEqual(r_help.status_code, 200, r_help.text)
            self.assertIn("Nén PDF", r_help.text)

            # 2) Attach a .txt file directly into the floating chat and ask about it
            boundary = "----ChatUploadBoundary"
            content = "Báo cáo doanh thu quý 4 năm 2026 đạt 12.500.000 VNĐ tại chi nhánh Hà Nội.".encode("utf-8")
            body = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="bao-cao.txt"\r\n'
                f"Content-Type: text/plain\r\n\r\n"
            ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")

            r_up = _asgi(
                "POST",
                "/api/chat/upload",
                body=body,
                headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            )
            self.assertEqual(r_up.status_code, 200, r_up.text)
            doc_id = r_up.json()["doc_id"]

            r_doc_q = _asgi(
                "POST",
                "/api/chat/assistant",
                json_body={"message": "Doanh thu quý 4 là bao nhiêu?", "doc_id": doc_id, "provider": "instant"},
            )
            self.assertEqual(r_doc_q.status_code, 200, r_doc_q.text)
            self.assertIn("12.500.000", r_doc_q.text)


if __name__ == "__main__":
    unittest.main()
