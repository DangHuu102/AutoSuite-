"""Tests for Gmail SMTP OTP verification & Forgot Password flow."""

from __future__ import annotations

import gc
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from officeflow.auth import AuthRepository, AuthService, ForgotResetInputModel, RegisterInputModel, ValidationError
from officeflow.mailer import MailDeliveryError, resolve_smtp_config
from officeflow import webapp
from tests.test_v07_pain_points import _asgi


class TestEmailOtpUnit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / "otp_unit.db"
        self.svc = AuthService(AuthRepository(self.db_path))

    def tearDown(self) -> None:
        gc.collect()
        self._tmp.cleanup()

    def test_gmail_app_password_strips_spaces_and_masks_in_safe_dict(self) -> None:
        res = self.svc.update_smtp_config(
            host="smtp.gmail.com",
            port=587,
            username="owner@gmail.com",
            password="abcd efgh ijkl mnop",
            from_name="AutoSuite Team",
        )
        self.assertTrue(res["configured"])
        self.assertTrue(res["has_password"])
        self.assertNotIn("password", res)
        self.assertTrue(res["email_otp_required"])
        cfg = self.svc.get_smtp_config()
        self.assertEqual(cfg.password, "abcdefghijklmnop")

    def test_signup_otp_lifecycle_cooldown_attempts_and_single_use(self) -> None:
        # Without SMTP, enabling require_email_otp must fail-closed (block fake signups!)
        self.svc.update_security_settings(require_email_otp=True)
        with self.assertRaises(ValidationError):
            self.svc.register(
                RegisterInputModel.from_dict(
                    {
                        "username": "fakeuser",
                        "email": "fake@gmail.com",
                        "password": "Password123",
                        "confirm_password": "Password123",
                    }
                )
            )
        self.assertIsNone(self.svc.repo.get_user_by_identifier("fake@gmail.com"))

        # Configure SMTP -> auto-requires OTP
        self.svc.update_smtp_config(
            username="sender@gmail.com",
            password="aaaa bbbb cccc dddd",
        )
        sent: list[tuple[str, str, str]] = []

        def fake_sender(_cfg, to_email: str, code: str, purpose: str, _ttl: int) -> None:
            sent.append((to_email, code, purpose))

        # Registration without OTP must fail
        dto_no_otp = RegisterInputModel.from_dict(
            {
                "username": "nguyenan",
                "email": "an@gmail.com",
                "password": "Password123",
                "confirm_password": "Password123",
            }
        )
        with self.assertRaises(ValidationError):
            self.svc.register(dto_no_otp)

        # Request OTP
        info = self.svc.request_email_otp("an@gmail.com", "register", sender=fake_sender)
        self.assertTrue(info["ok"])
        self.assertEqual(len(sent), 1)
        code1 = sent[0][1]
        self.assertEqual(len(code1), 6)
        self.assertTrue(code1.isdigit())

        # Immediate resend blocked by 60s cooldown
        with self.assertRaises(ValidationError) as ctx:
            self.svc.request_email_otp("an@gmail.com", "register", sender=fake_sender)
        self.assertIn("đợi", str(ctx.exception).lower())

        # Wrong OTP fails
        dto_bad = RegisterInputModel.from_dict(
            {
                "username": "nguyenan",
                "email": "an@gmail.com",
                "otp_code": "000000" if code1 != "000000" else "999999",
                "password": "Password123",
                "confirm_password": "Password123",
            }
        )
        with self.assertRaises(ValidationError):
            self.svc.register(dto_bad)

        # Correct OTP succeeds and marks email_verified=True
        dto_ok = RegisterInputModel.from_dict(
            {
                "username": "nguyenan",
                "email": "an@gmail.com",
                "otp_code": code1,
                "password": "Password123",
                "confirm_password": "Password123",
            }
        )
        user_vm, _tok, _ttl = self.svc.register(dto_ok)
        self.assertTrue(user_vm.email_verified)

        # OTP is single-use: verifying again fails
        with self.assertRaises(ValidationError):
            self.svc.verify_email_otp("an@gmail.com", "register", code1)

    def test_forgot_password_anti_enumeration_and_reset(self) -> None:
        # Register user while SMTP not configured
        u, _, _ = self.svc.register(
            RegisterInputModel.from_dict(
                {
                    "username": "member1",
                    "email": "member1@gmail.com",
                    "password": "OldPassword1!",
                    "confirm_password": "OldPassword1!",
                }
            )
        )
        self.assertEqual(u.email, "member1@gmail.com")

        # Without SMTP -> MailDeliveryError
        with self.assertRaises(MailDeliveryError):
            self.svc.request_email_otp("member1@gmail.com", "reset")

        self.svc.update_smtp_config(username="bot@gmail.com", password="xxxx yyyy zzzz wwww")
        sent: list[tuple[str, str, str]] = []

        def fake_sender(_cfg, to_email: str, code: str, purpose: str, _ttl: int) -> None:
            sent.append((to_email, code, purpose))

        # Unknown email: returns ok without sending any email (anti-enumeration)
        res_unknown = self.svc.request_email_otp("nobody@gmail.com", "reset", sender=fake_sender)
        self.assertTrue(res_unknown["ok"])
        self.assertEqual(len(sent), 0)

        # Real email: sends reset OTP
        res_real = self.svc.request_email_otp("member1@gmail.com", "reset", sender=fake_sender)
        self.assertTrue(res_real["ok"])
        self.assertEqual(len(sent), 1)
        reset_code = sent[0][1]

        # Reset password with OTP
        self.svc.reset_password_with_otp(
            ForgotResetInputModel.from_dict(
                {
                    "email": "member1@gmail.com",
                    "otp_code": reset_code,
                    "new_password": "NewPassword9!",
                    "confirm_password": "NewPassword9!",
                }
            )
        )

        # Old password fails, new password works
        from officeflow.auth import LoginInputModel

        with self.assertRaises(ValidationError):
            self.svc.login(LoginInputModel("member1@gmail.com", "OldPassword1!"))
        logged, _, _ = self.svc.login(LoginInputModel("member1@gmail.com", "NewPassword9!"))
        self.assertEqual(logged.email, "member1@gmail.com")


class TestEmailOtpWebApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / "otp_web.db"
        self._old_auth = webapp._auth_service
        self._old_otp_lim = webapp._otp_limiter
        self._old_reg_lim = webapp._register_limiter
        webapp._auth_service = AuthService(AuthRepository(self.db_path))
        webapp._auth_service.ensure_default_admin()
        webapp._otp_limiter = None
        webapp._register_limiter = None

    def tearDown(self) -> None:
        webapp._auth_service = self._old_auth
        webapp._otp_limiter = self._old_otp_lim
        webapp._register_limiter = self._old_reg_lim
        gc.collect()
        self._tmp.cleanup()

    def test_admin_smtp_and_full_otp_http_flow(self) -> None:
        # Guest cannot access admin SMTP
        r_unauth = _asgi("GET", "/api/admin/smtp")
        self.assertEqual(r_unauth.status_code, 401)

        # Login as Admin
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123"},
        )
        self.assertEqual(r_login.status_code, 200)
        admin_cookies = r_login.cookies

        # Configure Gmail SMTP via Admin endpoint
        r_cfg = _asgi(
            "PATCH",
            "/api/admin/smtp",
            json_body={
                "username": "autosuite.demo@gmail.com",
                "password": "abcd efgh ijkl mnop",
                "host": "smtp.gmail.com",
                "port": 587,
                "from_name": "AutoSuite",
            },
            cookies=admin_cookies,
        )
        self.assertEqual(r_cfg.status_code, 200, r_cfg.text)
        self.assertTrue(r_cfg.json()["smtp"]["configured"])
        self.assertTrue(r_cfg.json()["smtp"]["email_otp_required"])

        # Capabilities now advertise email_otp_required = True
        cap = _asgi("GET", "/api/capabilities").json()
        self.assertTrue(cap["smtp_configured"])
        self.assertTrue(cap["email_otp_required"])

        captured: list[str] = []

        def fake_send(_cfg, _to: str, code: str, _purpose: str, _ttl: int = 10) -> None:
            captured.append(code)

        with patch("officeflow.mailer.send_otp_email", side_effect=fake_send):
            # 1) Send signup OTP
            r_otp = _asgi(
                "POST",
                "/api/auth/otp/send",
                json_body={"email": "student@gmail.com", "purpose": "register"},
            )
            self.assertEqual(r_otp.status_code, 200, r_otp.text)
            self.assertEqual(len(captured), 1)
            reg_code = captured[-1]

            # 2) Register with OTP
            r_reg = _asgi(
                "POST",
                "/api/auth/register",
                json_body={
                    "username": "student1",
                    "email": "student@gmail.com",
                    "otp_code": reg_code,
                    "password": "FirstPassword1!",
                    "confirm_password": "FirstPassword1!",
                },
            )
            self.assertEqual(r_reg.status_code, 201, r_reg.text)
            self.assertTrue(r_reg.json()["user"]["email_verified"])
            user_cookies = r_reg.cookies

            # Non-admin user gets 403 on /api/admin/smtp
            self.assertEqual(_asgi("GET", "/api/admin/smtp", cookies=user_cookies).status_code, 403)

            # 3) Forgot password -> send reset OTP
            r_fotp = _asgi(
                "POST",
                "/api/auth/otp/send",
                json_body={"email": "student@gmail.com", "purpose": "reset"},
            )
            self.assertEqual(r_fotp.status_code, 200, r_fotp.text)
            self.assertEqual(len(captured), 2)
            reset_code = captured[-1]

            # 4) Reset password
            r_reset = _asgi(
                "POST",
                "/api/auth/forgot-password/reset",
                json_body={
                    "email": "student@gmail.com",
                    "otp_code": reset_code,
                    "new_password": "SecondPassword2!",
                    "confirm_password": "SecondPassword2!",
                },
            )
            self.assertEqual(r_reset.status_code, 200, r_reset.text)

            # 5) Login with new password succeeds
            r_new = _asgi(
                "POST",
                "/api/auth/login",
                json_body={"identifier": "student@gmail.com", "password": "SecondPassword2!"},
            )
            self.assertEqual(r_new.status_code, 200, r_new.text)


if __name__ == "__main__":
    unittest.main()
