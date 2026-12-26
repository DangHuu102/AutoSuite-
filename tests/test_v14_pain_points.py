"""Comprehensive v1.4.0 regression tests covering document engines, security, VPS stability & UX APIs."""

from __future__ import annotations

import base64
import gc
import io
import json
from pathlib import Path
import re
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from officeflow import webapp
from officeflow.auth import AuthRepository, AuthService, RegisterInputModel, ValidationError
from tests.test_v07_pain_points import _asgi


def _make_rotated_pdf(path: Path) -> None:
    import pymupdf as fitz

    doc = fitz.open()
    for rot in (90, 270):
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 100), f"Rotated page {rot}", fontsize=14)
        page.set_rotation(rot)
    doc.save(str(path))
    doc.close()


def _make_vn_table_pdf(path: Path) -> None:
    import pymupdf as fitz

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    rows = [
        ["San pham", "So luong", "Don gia", "Thanh tien"],
        ["Giay A4", "1.500", "450000", "25.000"],
        ["But bi", "200", "3.500", "700000"],
    ]
    x0, y0, col_w, row_h = 40, 60, 125, 28
    for r_idx, row in enumerate(rows):
        y = y0 + r_idx * row_h
        for c_idx, val in enumerate(row):
            x = x0 + c_idx * col_w
            rect = fitz.Rect(x, y, x + col_w, y + row_h)
            page.draw_rect(rect, color=(0, 0, 0), width=0.8)
            page.insert_text((x + 6, y + 18), val, fontsize=10)
    doc.save(str(path))
    doc.close()


def _make_sig_png() -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (220, 80), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.line([(16, 56), (90, 22), (160, 58), (205, 30)], fill=(15, 23, 42, 255), width=6)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


class TestV14PainPoints(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "v14.db"
        self.repo = AuthRepository(self.db_path)
        self.svc = AuthService(self.repo)
        self.svc.ensure_default_admin()
        self._prev_auth = webapp._auth_service
        self._prev_up_lim = webapp._upload_limiter
        self._prev_otp_lim = webapp._otp_limiter
        webapp._auth_service = self.svc
        webapp._upload_limiter = None
        webapp._otp_limiter = None

    def tearDown(self) -> None:
        webapp._auth_service = self._prev_auth
        webapp._upload_limiter = self._prev_up_lim
        webapp._otp_limiter = self._prev_otp_lim
        gc.collect()
        self._tmp.cleanup()

    def test_rotated_pdf_sign_and_stamp_normalize_rotation(self) -> None:
        import pymupdf as fitz
        from officeflow.pdf_tools import sign_pdf, stamp_pdf

        src = self.tmp_dir / "rotated.pdf"
        _make_rotated_pdf(src)

        signed = self.tmp_dir / "rotated-signed.pdf"
        res_s = sign_pdf(
            src,
            signed,
            signature_png_bytes=_make_sig_png(),
            page_target="all",
            position="bottom_right",
            scale_pct=28,
        )
        self.assertEqual(res_s.page_count, 2)
        with fitz.open(str(signed)) as doc:
            self.assertEqual(len(doc), 2)
            # Normalization removes /Rotate so visual placement matches upright geometry
            for page in doc:
                self.assertEqual(page.rotation, 0)
                self.assertGreater(len(page.get_images()), 0)

        stamped = self.tmp_dir / "rotated-stamped.pdf"
        res_w = stamp_pdf(
            src,
            stamped,
            watermark_text="BẢN NHÁP · ĐÓNG DẤU",
            add_page_numbers=True,
        )
        self.assertEqual(res_w.page_count, 2)
        with fitz.open(str(stamped)) as doc:
            self.assertEqual(len(doc), 2)
            for page in doc:
                self.assertEqual(page.rotation, 0)
                txt = page.get_text("text")
                self.assertIn("Trang", txt)

    def test_pdf_to_xlsx_preserves_vietnamese_thousands_strips_surrogates_and_builds_preview(self) -> None:
        from officeflow.pdf_tools import _xml_escape, pdf_to_xlsx

        # Surrogate + control chars must be stripped cleanly
        cleaned_xml = _xml_escape("A\x00B\ud800C\ufffeD")
        self.assertNotIn("\x00", cleaned_xml)
        self.assertNotIn("\ud800", cleaned_xml)
        self.assertEqual(cleaned_xml, "ABCD")

        src = self.tmp_dir / "vn-table.pdf"
        _make_vn_table_pdf(src)
        out_xlsx = self.tmp_dir / "vn-table.xlsx"
        res = pdf_to_xlsx(src, out_xlsx, suggested_name="vn-table.xlsx")
        self.assertTrue(out_xlsx.is_file())
        self.assertTrue(len(res.preview_blocks) >= 1)
        self.assertEqual(res.preview_blocks[0]["type"], "table")
        with zipfile.ZipFile(out_xlsx, "r") as zf:
            xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        # Vietnamese thousands "1.500" and "25.000" must NOT be corrupted to numeric floats 1.5 / 25.0
        self.assertIn("1.500", xml)
        self.assertNotIn("<v>1.5</v>", xml)
        self.assertNotIn("<v>25.0</v>", xml)
        self.assertIn("<v>450000</v>", xml)

    def test_commit_staged_pdf_preserves_xlsx_and_png_extensions(self) -> None:
        from officeflow.models import OutputPdf
        from officeflow.staging import commit_staged_pdf

        dst_dir = self.tmp_dir / "out"
        dst_dir.mkdir()
        staged_xlsx = self.tmp_dir / "tmp.xlsx"
        staged_xlsx.write_bytes(b"PK\x03\x04dummy-xlsx")
        out_xlsx = OutputPdf(
            output_id="1" * 32,
            source_id="2" * 32,
            proposed_name="Bao-cao.xlsx",
            final_name="Bao-cao.xlsx",
            staging_path=staged_xlsx,
        )
        final_xlsx = commit_staged_pdf(out_xlsx, dst_dir, "Bao-cao.xlsx")
        self.assertEqual(final_xlsx.suffix, ".xlsx")
        self.assertTrue(final_xlsx.is_file())

        staged_png = self.tmp_dir / "tmp.png"
        staged_png.write_bytes(_make_sig_png())
        out_png = OutputPdf(
            output_id="3" * 32,
            source_id="4" * 32,
            proposed_name="Trang-1.png",
            final_name="Trang-1.png",
            staging_path=staged_png,
        )
        final_png = commit_staged_pdf(out_png, dst_dir, "Trang-1.png")
        self.assertEqual(final_png.suffix, ".png")
        self.assertTrue(final_png.is_file())

    def test_empty_or_malformed_page_plan_is_rejected_and_ocr_noise_preserves_tokens(self) -> None:
        from officeflow.batch import convert_batch, create_batch_job
        from officeflow.models import SourceStatus
        from officeflow.pdf_to_word import _is_ocr_noise_span

        # Meaningful short tokens must NOT be treated as OCR noise
        for keep_tok in ("50%", "1/2", "$5", "A", "#1", "N/A", "A+"):
            self.assertFalse(_is_ocr_noise_span(keep_tok), f"Should preserve {keep_tok!r}")
        for drop_tok in ("...", "---", "___", "|||"):
            self.assertTrue(_is_ocr_noise_span(drop_tok), f"Should drop {drop_tok!r}")

        src = self.tmp_dir / "plan-src.pdf"
        _make_vn_table_pdf(src)

        class _Buf:
            def __init__(self, p: Path) -> None:
                self.name = p.name
                self._bio = io.BytesIO(p.read_bytes())

            def read(self, n: int = -1) -> bytes:
                return self._bio.read(n)

        for bad_plan in ("[]", "not-valid-json"):
            job = create_batch_job(
                [_Buf(src)],
                None,
                target_format="pdf",
                pdf_operation="split_pdf",
                page_plan_json=bad_plan,
            )
            convert_batch(job, None, None)
            self.assertEqual(len(job.outputs), 0, f"Bad page_plan {bad_plan!r} must not produce outputs")
            self.assertEqual(job.sources[0].status, SourceStatus.FAILED)

    def test_protect_and_unlock_preserve_whitespace_password_and_bookmarks(self) -> None:
        from pypdf import PdfReader, PdfWriter
        from officeflow.pdf_tools import protect_pdf, unlock_pdf

        src = self.tmp_dir / "bookmarked.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        writer.add_outline_item("Chuong 1", 0)
        with src.open("wb") as fh:
            writer.write(fh)

        locked = self.tmp_dir / "locked.pdf"
        protect_pdf(src, locked, password=" pass 123 ")
        unlocked = self.tmp_dir / "unlocked.pdf"
        unlock_pdf(locked, unlocked, password=" pass 123 ")

        reader = PdfReader(str(unlocked))
        self.assertFalse(reader.is_encrypted)
        self.assertTrue(len(reader.outline) >= 1)

    def test_security_headers_csp_and_streaming_body_limit_413(self) -> None:
        r_index = _asgi("GET", "/")
        self.assertEqual(r_index.status_code, 200)
        csp = r_index.headers.get("content-security-policy", "")
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", csp)
        self.assertEqual(r_index.headers.get("x-frame-options"), "SAMEORIGIN")
        self.assertEqual(r_index.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(r_index.headers.get("referrer-policy"), "strict-origin-when-cross-origin")
        self.assertIn("camera=()", r_index.headers.get("permissions-policy", ""))
        # Ensure zero inline <script> blocks remain in index.html
        html_text = r_index.text
        self.assertNotRegex(html_text, re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE))
        self.assertIn("/static/theme-init.js", html_text)

        # Oversized JSON body (> 256 KB) rejected with 413 even without Content-Length header
        huge_body = b'{"identifier":"' + (b"a" * (300 * 1024)) + b'"}'
        r_413 = _asgi(
            "POST",
            "/api/auth/login",
            headers={"content-type": "application/json"},
            body=huge_body,
        )
        self.assertEqual(r_413.status_code, 413)

    def test_doc_chat_ooxml_zip_cap_and_prompt_budget_preserves_excerpt(self) -> None:
        from officeflow.doc_chat import (
            _MAX_STREAM_CHARS,
            _extract_pptx_pages,
            _guard_repetition_stream,
            _trim_messages_to_budget,
        )

        # 1) _trim_messages_to_budget must NEVER drop messages[1] (<document_excerpt>)
        msgs = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "<document_excerpt>\n" + ("X" * 3000) + "\n</document_excerpt>"},
            {"role": "assistant", "content": "Ack " + ("Y" * 1200)},
            {"role": "user", "content": "Question?"},
        ]
        trimmed = _trim_messages_to_budget(msgs, max_total_chars=2500)
        joined = "\n".join(m["content"] for m in trimmed)
        self.assertIn("<document_excerpt>", joined)
        self.assertIn("Question?", trimmed[-1]["content"])

        # 2) Oversized slide XML inside PPTX is safely skipped without OOM
        bomb_pptx = self.tmp_dir / "huge.pptx"
        big_xml = (
            b'<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            + (b"<a:p><a:r><a:t>" + b"A" * 1000 + b"</a:t></a:r></a:p>") * 6000
            + b"</p:sld>"
        )
        with zipfile.ZipFile(bomb_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("ppt/slides/slide1.xml", big_xml)
        pages = _extract_pptx_pages(bomb_pptx)
        self.assertEqual(pages, [])

        # 3) Repetition guard caps runaway non-repeating stream at _MAX_STREAM_CHARS
        chunks = [f"chunk-{i}-abcdef " for i in range(4000)]
        out = "".join(_guard_repetition_stream(iter(chunks)))
        self.assertLessEqual(len(out), _MAX_STREAM_CHARS)

    def test_auth_ssrf_key_exfil_guard_otp_preserve_and_mailer_starttls_fail_closed(self) -> None:
        from officeflow.mailer import MailDeliveryError, SmtpConfig, send_otp_email

        # 1) Block IPv4-mapped IPv6 loopback, userinfo, query strings, trailing-dot localhost
        for bad_url in (
            "https://[::ffff:127.0.0.1]/v1",
            "https://user:pass@api.openai.com/v1",
            "https://api.openai.com/v1?foo=bar",
            "https://localhost./v1",
        ):
            with self.assertRaises(ValidationError, msg=f"Must reject {bad_url}"):
                self.svc.update_ai_config(base_url=bad_url)

        # 2) Swapping base_url to a different host without a new api_key must fail (no key exfil!)
        self.svc.update_ai_config(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            api_key="AIzaSySecretKeyForGemini1234",
            model="gemini-2.5-flash",
        )
        with self.assertRaises(ValidationError):
            self.svc.update_ai_config(base_url="https://api.groq.com/openai/v1")

        # Updating only model (keeping same base_url) still succeeds cleanly
        same = self.svc.update_ai_config(
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            model="gemini-2.5-pro",
        )
        self.assertTrue(same["configured"])
        self.assertEqual(same["model"], "gemini-2.5-pro")

        # 3) Colliding username during OTP registration must NOT burn the user's valid OTP
        self.svc.update_smtp_config(username="bot@gmail.com", password="aaaa bbbb cccc dddd")
        codes: list[str] = []
        self.svc.request_email_otp(
            "newbie@gmail.com",
            "register",
            sender=lambda _c, _to, code, _p, _t: codes.append(code),
        )
        self.assertEqual(len(codes), 1)
        # Try registering with existing username "admin"
        with self.assertRaises(ValidationError):
            self.svc.register(
                RegisterInputModel.from_dict(
                    {
                        "username": "admin",
                        "email": "newbie@gmail.com",
                        "otp_code": codes[0],
                        "password": "Password123",
                        "confirm_password": "Password123",
                    }
                )
            )
        # Same OTP must STILL work when user picks a free username!
        u, _, _ = self.svc.register(
            RegisterInputModel.from_dict(
                {
                    "username": "newbie_ok",
                    "email": "newbie@gmail.com",
                    "otp_code": codes[0],
                    "password": "Password123",
                    "confirm_password": "Password123",
                }
            )
        )
        self.assertTrue(u.email_verified)

        # 4) Mailer STARTTLS must fail closed if server does not advertise starttls
        mock_srv = MagicMock()
        mock_srv.has_extn.return_value = False
        mock_srv.__enter__.return_value = mock_srv
        cfg = SmtpConfig(
            host="smtp.gmail.com",
            port=587,
            username="bot@gmail.com",
            password="abcdefghijklmnop",
            from_name="AutoSuite",
        )
        with (
            patch("officeflow.mailer._assert_safe_smtp_host", return_value=None),
            patch("smtplib.SMTP", return_value=mock_srv),
        ):
            with self.assertRaises(MailDeliveryError):
                send_otp_email(cfg, "dest@gmail.com", "123456", "register")

    def test_ai_filter_custom_base_url_and_xlsx_preview_blocks_endpoint(self) -> None:
        from officeflow import ai_filter

        # 1) ai_filter.suggest_filter_openai honors custom base_url via /chat/completions
        src_ai = self.tmp_dir / "inv.pdf"
        _make_vn_table_pdf(src_ai)
        ai_filter.set_cloud_ai_override(
            api_key="gsk_test_key_123456",
            base_url="https://api.groq.com/openai/v1",
        )
        captured_urls: list[str] = []

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _n: int = -1) -> bytes:
                return json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "decision": "keep",
                                            "category": "Tài chính",
                                            "suggested_basename": "Hoa-don-2026",
                                            "reason": "Hóa đơn hợp lệ.",
                                        }
                                    )
                                }
                            }
                        ]
                    }
                ).encode("utf-8")

        class _FakeOpener:
            def open(self, req, timeout=0):
                captured_urls.append(req.full_url)
                return _FakeResp()

        try:
            with patch("urllib.request.build_opener", return_value=_FakeOpener()):
                sug = ai_filter.suggest_filter_openai(
                    src_ai,
                    "llama-3.3-70b-versatile",
                    "Giữ hóa đơn",
                    "inv.pdf",
                )
            self.assertEqual(sug.decision, "keep")
            self.assertEqual(sug.category, "Tài chính")
            self.assertEqual(sug.suggested_basename, "Hoa-don-2026")
            self.assertEqual(captured_urls, ["https://api.groq.com/openai/v1/chat/completions"])
        finally:
            ai_filter.set_cloud_ai_override(api_key="", base_url="")

        # 2) PDF -> Excel E2E exposes has_preview_blocks & /preview-blocks returns table rows
        src = self.tmp_dir / "e2e-tbl.pdf"
        _make_vn_table_pdf(src)
        pdf_bytes = src.read_bytes()
        boundary = "----AutoSuiteV14XlsxPreview"
        body = b"".join(
            [
                f'--{boundary}\r\nContent-Disposition: form-data; name="target_format"\r\n\r\nxlsx\r\n'.encode("utf-8"),
                f'--{boundary}\r\nContent-Disposition: form-data; name="pdf_operation"\r\n\r\npdf_to_xlsx\r\n'.encode("utf-8"),
                f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="e2e-tbl.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode("utf-8")
                + pdf_bytes
                + f"\r\n--{boundary}--\r\n".encode("utf-8"),
            ]
        )
        r = _asgi(
            "POST",
            "/api/jobs",
            headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            body=body,
        )
        self.assertEqual(r.status_code, 202, r.text)
        jid = r.json()["job_id"]
        snap = {}
        for _ in range(120):
            snap = _asgi("GET", f"/api/jobs/{jid}").json()
            if snap["status"] in {"review", "failed"}:
                break
            time.sleep(0.08)
        self.assertEqual(snap["status"], "review", snap)
        out0 = snap["outputs"][0]
        self.assertTrue(out0["has_preview_blocks"])

        pb = _asgi("GET", f"/api/jobs/{jid}/outputs/{out0['output_id']}/preview-blocks")
        self.assertEqual(pb.status_code, 200)
        blocks = pb.json()["blocks"]
        self.assertTrue(len(blocks) >= 1)
        self.assertEqual(blocks[0]["type"], "table")
        flat_cells = [c for row in blocks[0]["rows"] for c in row]
        self.assertIn("1.500", flat_cells)


if __name__ == "__main__":
    unittest.main()
