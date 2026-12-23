"""Regression tests for v1.0.2 pain-point fixes (AI endpoint auth, clear history isolation, DOM integrity)."""

from __future__ import annotations

import gc
from pathlib import Path
import re
import tempfile
import unittest

from officeflow import webapp
from officeflow.auth import AuthRepository, AuthService, RegisterInputModel
from tests.test_v07_pain_points import _asgi


class TestV10PainPoints(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_dir = Path(self._tmp.name)
        self.repo = AuthRepository(self.tmp_dir / "v10.db")
        self.svc = AuthService(self.repo)
        self.svc.ensure_default_admin()
        self._prev_auth = webapp._auth_service
        webapp._auth_service = self.svc

    def tearDown(self) -> None:
        webapp._auth_service = self._prev_auth
        gc.collect()
        self._tmp.cleanup()

    def _login_cookie(self, identifier: str, password: str) -> str:
        res = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": identifier, "password": password, "remember": True},
        )
        self.assertEqual(res.status_code, 200, res.text)
        cookie = res.headers.get("set-cookie", "").split(";", 1)[0]
        self.assertTrue(cookie)
        return cookie

    def test_ai_info_endpoints_require_auth_when_enabled(self) -> None:
        self.svc.update_security_settings(require_auth=True, allow_registration=True)

        # Guest cannot probe internal AI status or local model list
        r1 = _asgi("GET", "/api/ai/models")
        self.assertEqual(r1.status_code, 401, r1.text)
        r2 = _asgi("GET", "/api/chat/status")
        self.assertEqual(r2.status_code, 401, r2.text)

        # Authenticated user can access both
        cookie = self._login_cookie("admin", "Admin@123")
        r3 = _asgi("GET", "/api/chat/status", headers={"cookie": cookie})
        self.assertEqual(r3.status_code, 200, r3.text)
        r4 = _asgi("GET", "/api/ai/models", headers={"cookie": cookie})
        self.assertEqual(r4.status_code, 200, r4.text)

    def test_clear_user_history_is_isolated_per_account(self) -> None:
        # Guest blocked
        r_guest = _asgi("DELETE", "/api/account/history")
        self.assertEqual(r_guest.status_code, 401)

        # Create two users and seed history for both
        u1, _, _ = self.svc.register(
            RegisterInputModel(
                username="alice_hist",
                email="alice.hist@example.com",
                password="Password123!",
                confirm_password="Password123!",
            )
        )
        u2, _, _ = self.svc.register(
            RegisterInputModel(
                username="bob_hist",
                email="bob.hist@example.com",
                password="Password123!",
                confirm_password="Password123!",
            )
        )
        self.repo.add_history(u1.id, "job1", "pdf", 2, "a.docx, b.docx", 1024)
        self.repo.add_history(u1.id, "job2", "docx", 1, "c.pdf", 2048)
        self.repo.add_history(u2.id, "job3", "pdf", 1, "bob.docx", 512)

        c1 = self._login_cookie("alice_hist", "Password123!")
        c2 = self._login_cookie("bob_hist", "Password123!")

        # Alice clears all her history
        r_clear = _asgi("DELETE", "/api/account/history", headers={"cookie": c1})
        self.assertEqual(r_clear.status_code, 200, r_clear.text)
        self.assertEqual(r_clear.json()["deleted_count"], 2)

        # Alice now has 0 items, Bob still has 1 item untouched
        h1 = _asgi("GET", "/api/account/history", headers={"cookie": c1}).json()
        h2 = _asgi("GET", "/api/account/history", headers={"cookie": c2}).json()
        self.assertEqual(len(h1["items"]), 0)
        self.assertEqual(len(h2["items"]), 1)
        self.assertEqual(h2["items"][0]["summary_names"], "bob.docx")

    def test_frontend_dom_ids_exist_in_index_html(self) -> None:
        root = Path(__file__).resolve().parents[1] / "src" / "officeflow" / "static"
        app_js = (root / "app.js").read_text(encoding="utf-8")
        index_html = (root / "index.html").read_text(encoding="utf-8")
        js_ids = set(re.findall(r'\$\("([^"]+)"\)', app_js))
        html_ids = set(re.findall(r'id="([^"]+)"', index_html))
        missing = sorted(js_ids - html_ids)
        self.assertEqual(missing, [], f"Missing DOM IDs referenced in app.js: {missing}")

    def test_private_proxy_honors_cf_ip_and_blocks_public_spoofing(self) -> None:
        class _FakeClient:
            def __init__(self, host: str) -> None:
                self.host = host

        class _FakeReq:
            def __init__(self, peer: str, hdrs: dict[str, str]) -> None:
                self.client = _FakeClient(peer)
                self.headers = hdrs

        # EXP Cloud internal reverse proxy (10.250.0.3) honors CF-Connecting-IP
        self.assertEqual(
            webapp._get_client_ip(_FakeReq("10.250.0.3", {"cf-connecting-ip": "203.0.113.88"})),  # type: ignore[arg-type]
            "203.0.113.88",
        )
        # Arbitrary public IP cannot spoof CF-Connecting-IP
        self.assertEqual(
            webapp._get_client_ip(_FakeReq("198.51.100.9", {"cf-connecting-ip": "203.0.113.88"})),  # type: ignore[arg-type]
            "198.51.100.9",
        )

    def test_openai_compatible_base_url_and_require_auth_bootstrap(self) -> None:
        import os
        from unittest.mock import patch
        from officeflow import doc_chat

        with patch.dict(
            os.environ,
            {"OFFICEFLOW_OPENAI_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai"},
            clear=False,
        ):
            self.assertEqual(
                doc_chat._resolve_openai_chat_url(),
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            )

        with patch.dict(
            os.environ,
            {"OFFICEFLOW_REQUIRE_AUTH": "1", "OFFICEFLOW_REQUIRE_EMAIL_OTP": "1"},
            clear=False,
        ):
            repo2 = AuthRepository(self.tmp_dir / "v10_boot.db")
            svc2 = AuthService(repo2)
            svc2.ensure_default_admin()
            sec2 = svc2.get_security_settings()
            self.assertTrue(sec2["require_auth"])
            self.assertTrue(sec2["require_email_otp"])

    def test_num_ctx_and_prompt_budget_enforced_in_ai_modules(self) -> None:
        import os
        from unittest.mock import patch
        from officeflow import ai_filter, doc_chat

        self.assertEqual(ai_filter._resolve_ollama_num_ctx(), 4096)
        self.assertEqual(doc_chat._resolve_ollama_num_ctx(), 4096)
        with patch.dict(os.environ, {"OFFICEFLOW_OLLAMA_NUM_CTX": "2048"}, clear=False):
            self.assertEqual(ai_filter._resolve_ollama_num_ctx(), 2048)
            self.assertEqual(doc_chat._resolve_ollama_num_ctx(), 2048)
        # Clamp extreme values so runaway context cannot burn RAM/tokens
        with patch.dict(os.environ, {"OFFICEFLOW_OLLAMA_NUM_CTX": "999999"}, clear=False):
            self.assertEqual(doc_chat._resolve_ollama_num_ctx(), 16384)

        # Prompt budget trimmer keeps total chars strictly <= budget
        bloated = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "A" * 5000},
            {"role": "assistant", "content": "B" * 4000},
            {"role": "user", "content": "C" * 4000},
            {"role": "user", "content": "Final question?"},
        ]
        trimmed = doc_chat._trim_messages_to_budget(bloated, max_total_chars=3000)
        self.assertLessEqual(sum(len(m["content"]) for m in trimmed), 3050)
        self.assertEqual(trimmed[0]["role"], "system")
        self.assertEqual(trimmed[-1]["content"], "Final question?")

    def test_disposable_and_typo_emails_blocked_on_register(self) -> None:
        from officeflow.auth import ValidationError

        with self.assertRaises(ValidationError) as ctx1:
            RegisterInputModel.from_dict(
                {
                    "username": "spammer1",
                    "email": "trash@yopmail.com",
                    "password": "Password123!",
                    "confirm_password": "Password123!",
                }
            )
        self.assertIn("email ảo", str(ctx1.exception).lower())

        with self.assertRaises(ValidationError) as ctx2:
            RegisterInputModel.from_dict(
                {
                    "username": "typo1",
                    "email": "huu@gmial.com",
                    "password": "Password123!",
                    "confirm_password": "Password123!",
                }
            )
        self.assertIn("@gmail.com", str(ctx2.exception))

    def test_pdf_to_images_rejects_encrypted_pdf_with_vietnamese_error(self) -> None:
        from pypdf import PdfWriter
        from officeflow.converter import ConversionError
        from officeflow.pdf_tools import pdf_to_images

        enc_pdf = self.tmp_dir / "locked.pdf"
        w = PdfWriter()
        w.add_blank_page(width=595, height=842)
        w.encrypt("Secret123")
        with enc_pdf.open("wb") as fh:
            w.write(fh)

        with self.assertRaises(ConversionError) as ctx:
            pdf_to_images(enc_pdf, self.tmp_dir / "imgs")
        self.assertIn("mật khẩu", str(ctx.exception).lower())


if __name__ == "__main__":
    unittest.main()
