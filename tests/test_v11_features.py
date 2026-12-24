"""End-to-end tests for AutoSuite v1.1 features:
- Visual PDF Page Organizer (thumbnails + reorder/delete/per-page rotate)
- Electronic Signature on PDF (sign_pdf)
- PDF -> Excel (.xlsx) table & text extraction (zero-dep OOXML)
"""

from __future__ import annotations

import base64
import gc
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image, ImageDraw
import pymupdf as fitz
from pypdf import PdfReader

from officeflow import webapp
from officeflow.auth import AuthRepository, AuthService
from officeflow.converter import ConversionError
from officeflow.pdf_tools import (
    organize_pdf_pages,
    pdf_to_xlsx,
    render_pdf_thumbnails,
    sign_pdf,
)
from tests.test_v07_pain_points import _asgi


def _make_multipage_pdf(path: Path, count: int = 3) -> None:
    doc = fitz.open()
    for i in range(1, count + 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), f"Trang so {i} - Tai lieu thu nghiem AutoSuite", fontsize=16)
    doc.save(str(path))
    doc.close()


def _make_table_pdf(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    # Draw a crisp 3x3 bordered table
    xs = [60, 140, 340, 480]
    ys = [80, 115, 150, 185]
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]))
    rows = [
        ["STT", "San pham", "Gia"],
        ["1", "Ban phim co", "450000"],
        ["2", "Chuot khong day", "250000"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            page.insert_text((xs[c_idx] + 8, ys[r_idx] + 22), val, fontsize=11)
    doc.save(str(path))
    doc.close()


def _make_signature_png() -> bytes:
    img = Image.new("RGBA", (240, 80), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.line([(20, 50), (90, 20), (160, 60), (220, 30)], fill=(29, 78, 216, 255), width=5)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    img.close()
    return buf.getvalue()


class TestV11Features(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_dir = Path(self._tmp.name)
        self.repo = AuthRepository(self.tmp_dir / "v11.db")
        self.svc = AuthService(self.repo)
        self.svc.ensure_default_admin()
        self._prev_auth = webapp._auth_service
        webapp._auth_service = self.svc

    def tearDown(self) -> None:
        webapp._auth_service = self._prev_auth
        gc.collect()
        self._tmp.cleanup()

    def test_visual_page_organizer_thumbnails_and_plan(self) -> None:
        src = self.tmp_dir / "three.pdf"
        _make_multipage_pdf(src, count=3)

        thumbs = render_pdf_thumbnails(src, max_pages=10, thumb_width=140)
        self.assertEqual(thumbs["total_pages"], 3)
        self.assertEqual(thumbs["rendered_pages"], 3)
        self.assertTrue(thumbs["pages"][0]["data_url"].startswith("data:image/jpeg;base64,"))

        # Reorder to [Page 3 (rotated 90), Page 1 (0)], dropping Page 2
        outs = organize_pdf_pages(
            src,
            self.tmp_dir / "org",
            page_plan=[{"page": 3, "rotate": 90}, {"page": 1, "rotate": 0}],
            base_stem="ho-so",
        )
        self.assertEqual(len(outs), 1)
        out_pdf = outs[0]
        self.assertEqual(out_pdf.page_count, 2)
        self.assertEqual(out_pdf.suggested_name, "ho-so-sap-xep.pdf")

        reader = PdfReader(str(out_pdf.path))
        self.assertEqual(len(reader.pages), 2)
        self.assertEqual(int(reader.pages[0].get("/Rotate") or 0) % 360, 90)
        self.assertIn("Trang so 3", reader.pages[0].extract_text() or "")
        self.assertIn("Trang so 1", reader.pages[1].extract_text() or "")

    def test_thumbnails_api_enforces_auth_and_returns_pages(self) -> None:
        self.svc.update_security_settings(require_auth=True, allow_registration=True)
        src = self.tmp_dir / "api-thumb.pdf"
        _make_multipage_pdf(src, count=2)
        pdf_bytes = src.read_bytes()

        boundary = "----AutoSuiteThumbBoundary"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="api-thumb.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n"
        ).encode("utf-8") + pdf_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        ct = f"multipart/form-data; boundary={boundary}"

        # Guest blocked when require_auth=True
        r_guest = _asgi("POST", "/api/pdf/thumbnails", headers={"content-type": ct}, body=body)
        self.assertEqual(r_guest.status_code, 401)

        # Authenticated user receives 2 thumbnails
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123", "remember": True},
        )
        cookie = r_login.headers.get("set-cookie", "").split(";", 1)[0]
        r_ok = _asgi(
            "POST",
            "/api/pdf/thumbnails",
            headers={"content-type": ct, "cookie": cookie},
            body=body,
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        data = r_ok.json()
        self.assertEqual(data["total_pages"], 2)
        self.assertEqual(len(data["pages"]), 2)

    def test_sign_pdf_embeds_signature_and_rejects_empty(self) -> None:
        src = self.tmp_dir / "contract.pdf"
        _make_multipage_pdf(src, count=2)
        sig_png = _make_signature_png()
        out_path = self.tmp_dir / "contract-signed.pdf"

        res = sign_pdf(
            src,
            out_path,
            signature_png_bytes=sig_png,
            page_target="last",
            position="bottom_right",
            scale_pct=24,
        )
        self.assertEqual(res.page_count, 2)
        self.assertTrue(out_path.is_file())
        doc = fitz.open(str(out_path))
        try:
            self.assertEqual(len(doc[0].get_images()), 0)
            self.assertGreaterEqual(len(doc[1].get_images()), 1)
        finally:
            doc.close()

        # Blank transparent PNG must be rejected cleanly
        blank_img = Image.new("RGBA", (100, 40), (0, 0, 0, 0))
        buf = io.BytesIO()
        blank_img.save(buf, format="PNG")
        with self.assertRaises(ConversionError):
            sign_pdf(src, self.tmp_dir / "fail.pdf", signature_png_bytes=buf.getvalue())

    def test_pdf_to_xlsx_extracts_tables_into_valid_ooxml(self) -> None:
        src = self.tmp_dir / "invoice.pdf"
        _make_table_pdf(src)
        out_xlsx = self.tmp_dir / "invoice.xlsx"

        res = pdf_to_xlsx(src, out_xlsx, suggested_name="invoice.xlsx")
        self.assertEqual(res.suggested_name, "invoice.xlsx")
        self.assertTrue(out_xlsx.is_file())

        with zipfile.ZipFile(out_xlsx, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("[Content_Types].xml", names)
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/styles.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("Ban phim co", sheet_xml)
            self.assertIn("<v>450000</v>", sheet_xml)

    def test_pdf_to_xlsx_and_sign_pdf_batch_api_e2e(self) -> None:
        import time

        src = self.tmp_dir / "tbl.pdf"
        _make_table_pdf(src)
        pdf_bytes = src.read_bytes()
        sig_b64 = "data:image/png;base64," + base64.b64encode(_make_signature_png()).decode("ascii")

        def _post_job(fields: dict[str, str]):
            boundary = "----AutoSuiteV11Job"
            parts = []
            for k, v in fields.items():
                parts.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
                )
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"tbl.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8")
                + pdf_bytes
                + f"\r\n--{boundary}--\r\n".encode("utf-8")
            )
            r = _asgi(
                "POST",
                "/api/jobs",
                headers={"content-type": f"multipart/form-data; boundary={boundary}"},
                body=b"".join(parts),
            )
            self.assertEqual(r.status_code, 202, r.text)
            jid = r.json()["job_id"]
            snap = {}
            for _ in range(120):
                snap = _asgi("GET", f"/api/jobs/{jid}").json()
                if snap["status"] in {"review", "failed"}:
                    break
                time.sleep(0.1)
            return jid, snap

        # 1) PDF -> Excel E2E
        jid1, snap1 = _post_job({"target_format": "xlsx", "pdf_operation": "pdf_to_xlsx"})
        self.assertEqual(snap1["status"], "review", snap1)
        self.assertEqual(len(snap1["outputs"]), 1)
        self.assertTrue(snap1["outputs"][0]["final_name"].endswith(".xlsx"))
        dl1 = _asgi("GET", f"/api/jobs/{jid1}/download?output_id={snap1['outputs'][0]['output_id']}")
        self.assertEqual(dl1.status_code, 200)
        self.assertIn("spreadsheetml", dl1.headers.get("content-type", ""))

        # 2) Sign PDF E2E
        jid2, snap2 = _post_job({
            "target_format": "pdf",
            "pdf_operation": "sign_pdf",
            "signature_data": sig_b64,
            "sign_page": "last",
            "sign_position": "bottom_right",
            "sign_scale": "24",
        })
        self.assertEqual(snap2["status"], "review", snap2)
        self.assertEqual(len(snap2["outputs"]), 1)
        self.assertTrue(snap2["outputs"][0]["final_name"].endswith("-da-ky.pdf"))

    def test_v111_multi_xlsx_zip_preserves_xlsx_extension_and_chain_auth(self) -> None:
        import time

        src = self.tmp_dir / "batch-tbl.pdf"
        _make_table_pdf(src)
        pdf_bytes = src.read_bytes()

        boundary = "----AutoSuiteMultiXlsx"
        body = b"".join([
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\nxlsx\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\npdf_to_xlsx\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"bang-1.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + pdf_bytes + b"\r\n",
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"bang-2.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + pdf_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ])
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
            time.sleep(0.1)
        self.assertEqual(snap["status"], "review", snap)
        self.assertEqual(len(snap["outputs"]), 2)

        zres = _asgi("GET", f"/api/jobs/{jid}/download-zip")
        self.assertEqual(zres.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zres.content), "r") as zf:
            znames = sorted(zf.namelist())
        self.assertEqual(len(znames), 2)
        for zn in znames:
            self.assertTrue(zn.endswith(".xlsx"), f"Expected .xlsx in ZIP, got {zn}")

        # Test chaining PDF -> Excel + require_auth guard on /api/jobs/{id}/chain
        b2 = "----AutoSuiteChainPdf"
        body2 = b"".join([
            f"--{b2}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\npdf\r\n".encode("utf-8"),
            f"--{b2}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\ncompress_pdf\r\n".encode("utf-8"),
            f"--{b2}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"ch.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + pdf_bytes + f"\r\n--{b2}--\r\n".encode("utf-8"),
        ])
        r2 = _asgi("POST", "/api/jobs", headers={"content-type": f"multipart/form-data; boundary={b2}"}, body=body2)
        self.assertEqual(r2.status_code, 202)
        jid_pdf = r2.json()["job_id"]
        snap_pdf = {}
        for _ in range(120):
            snap_pdf = _asgi("GET", f"/api/jobs/{jid_pdf}").json()
            if snap_pdf["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(snap_pdf["status"], "review", snap_pdf)
        out_id = snap_pdf["outputs"][0]["output_id"]

        # Enable require_auth and confirm guest cannot call /chain
        self.svc.update_security_settings(require_auth=True, allow_registration=True)
        r_chain_guest = _asgi(
            "POST",
            f"/api/jobs/{jid_pdf}/chain",
            json_body={"output_id": out_id, "target_format": "xlsx", "pdf_operation": "pdf_to_xlsx"},
        )
        self.assertEqual(r_chain_guest.status_code, 401)

        # Authenticated user can chain PDF -> Excel
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123", "remember": True},
        )
        cookie = r_login.headers.get("set-cookie", "").split(";", 1)[0]
        r_chain_ok = _asgi(
            "POST",
            f"/api/jobs/{jid_pdf}/chain",
            headers={"cookie": cookie},
            json_body={"output_id": out_id, "target_format": "xlsx", "pdf_operation": "pdf_to_xlsx"},
        )
        self.assertEqual(r_chain_ok.status_code, 202, r_chain_ok.text)
        jid_chained = r_chain_ok.json()["job_id"]
        snap_ch = {}
        for _ in range(120):
            snap_ch = _asgi("GET", f"/api/jobs/{jid_chained}", headers={"cookie": cookie}).json()
            if snap_ch["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(snap_ch["status"], "review", snap_ch)
        self.assertTrue(snap_ch["outputs"][0]["final_name"].endswith(".xlsx"))

    def test_assistant_instant_help_covers_v11_tools_and_never_repeats_verbatim(self) -> None:
        from officeflow.doc_chat import _instant_help_answer

        r_sign = _instant_help_answer("Làm sao ký tên điện tử lên PDF?")
        self.assertIn("Ký điện tử", r_sign)
        self.assertIn("Hoàn tác", r_sign)

        r_xlsx = _instant_help_answer("Chuyển PDF sang Excel kiểu gì?")
        self.assertIn(".xlsx", r_xlsx)

        r_org = _instant_help_answer("Cách sắp xếp trang và xóa trang PDF")
        self.assertIn("lưới ảnh thu nhỏ", r_org)

        # Anti-repetition guard: asking twice in a row must NOT repeat the exact same response
        r1 = _instant_help_answer("bạn có thể giúp được gì?")
        r2 = _instant_help_answer("bạn có thể giúp được gì?", history=[{"role": "assistant", "content": r1}])
        self.assertNotEqual(r1, r2)

        f1 = _instant_help_answer("hôm nay thời tiết thế nào")
        f2 = _instant_help_answer("còn ngày mai thì sao", history=[{"role": "assistant", "content": f1}])
        self.assertNotEqual(f1, f2)

    def test_v112_repetition_guard_and_encrypted_admin_ai_config(self) -> None:
        from unittest.mock import patch
        from officeflow import doc_chat

        # 1) Streaming repetition guard halts degenerate loops while preserving normal text
        normal = "".join(doc_chat._guard_repetition_stream(iter(["Xin ", "chào ", "bạn ", "AutoSuite!"])))
        self.assertEqual(normal, "Xin chào bạn AutoSuite!")

        loop_tokens = ["Tài liệu này "] + ["bị lặp từ "] * 12
        guarded = "".join(doc_chat._guard_repetition_stream(iter(loop_tokens)))
        self.assertLess(guarded.count("bị lặp từ"), 5, f"Loop not halted: {guarded}")

        # 2) Extractive local answer deduplicates repeated lines across pages
        pages = [
            doc_chat.PageChunk(1, "Tong gia tri hop dong: 120.000.000 VND\nTong gia tri hop dong: 120.000.000 VND"),
            doc_chat.PageChunk(2, "Tong gia tri hop dong: 120.000.000 VND\nNgay ky: 12/05/2026"),
        ]
        ans = doc_chat._instant_local_answer("hd.pdf", pages, pages, "so tien va ngay ky")
        self.assertEqual(ans.count("120.000.000 VND"), 1)

        # 3) Admin Cloud AI config API: RBAC + SSRF guard + encrypted at rest + runtime sync
        r_guest = _asgi("GET", "/api/admin/ai")
        self.assertEqual(r_guest.status_code, 401)

        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123", "remember": True},
        )
        cookie = r_login.headers.get("set-cookie", "").split(";", 1)[0]

        # Reject private/local SSRF base URL
        r_ssrf = _asgi(
            "PATCH",
            "/api/admin/ai",
            headers={"cookie": cookie},
            json_body={"base_url": "http://127.0.0.1:8080/v1", "api_key": "sk-test-secret-9999"},
        )
        self.assertEqual(r_ssrf.status_code, 400)

        # Save valid HTTPS Gemini config and confirm encrypted storage in SQLite
        secret_key = "AIzaSyTestEncryptedKey1234567890"
        r_save = _asgi(
            "PATCH",
            "/api/admin/ai",
            headers={"cookie": cookie},
            json_body={
                "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                "model": "gemini-2.5-flash",
                "api_key": secret_key,
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)
        ai_data = r_save.json()["ai"]
        self.assertTrue(ai_data["configured"])
        self.assertEqual(ai_data["model"], "gemini-2.5-flash")
        self.assertNotIn(secret_key, r_save.text)

        raw_db_val = self.repo.get_setting("ai_api_key", "")
        self.assertTrue(raw_db_val.startswith("enc1$"), f"Key must be encrypted at rest, got {raw_db_val[:12]}")
        self.assertNotIn(secret_key, raw_db_val)

        # Runtime backend detects configured key & test endpoint succeeds when mocked
        self.assertTrue(doc_chat.detect_chat_backend()["openai_ready"])
        with patch("officeflow.doc_chat.test_cloud_ai_connection", return_value="Kết nối thành công tới gemini-2.5-flash!"):
            r_test = _asgi("POST", "/api/admin/ai/test", headers={"cookie": cookie})
            self.assertEqual(r_test.status_code, 200, r_test.text)
            self.assertIn("thành công", r_test.json()["message"])

        # Clear key cleanly
        r_clr = _asgi(
            "PATCH",
            "/api/admin/ai",
            headers={"cookie": cookie},
            json_body={"api_key": "__CLEAR__"},
        )
        self.assertEqual(r_clr.status_code, 200)
        self.assertEqual(self.repo.get_setting("ai_api_key", ""), "")
        doc_chat.set_cloud_ai_override(api_key="", base_url="", model="")

    def test_v120_unlock_encrypted_pdf_batch_and_digital_sig_guard_and_name_dedup(self) -> None:
        import time
        from pypdf import PdfWriter
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
        from officeflow.ocr import OCRProcessor
        from officeflow.pdf_tools import protect_pdf

        # 1) Create an encrypted PDF and verify unlock_pdf works end-to-end via /api/jobs
        plain_pdf = self.tmp_dir / "secret-src.pdf"
        _make_multipage_pdf(plain_pdf, count=2)
        locked_pdf = self.tmp_dir / "locked.pdf"
        protect_pdf(plain_pdf, locked_pdf, password="MyPass2026")
        locked_bytes = locked_pdf.read_bytes()

        boundary = "----AutoSuiteUnlockBoundary"
        body = b"".join([
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\npdf\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\nunlock_pdf\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"pdf_password\"\r\n\r\nMyPass2026\r\n".encode("utf-8"),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"locked.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8")
            + locked_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ])
        r = _asgi("POST", "/api/jobs", headers={"content-type": f"multipart/form-data; boundary={boundary}"}, body=body)
        self.assertEqual(r.status_code, 202, r.text)
        jid = r.json()["job_id"]
        snap = {}
        for _ in range(120):
            snap = _asgi("GET", f"/api/jobs/{jid}").json()
            if snap["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(snap["status"], "review", snap)
        self.assertEqual(len(snap["outputs"]), 1, snap)
        self.assertTrue(snap["outputs"][0]["final_name"].endswith("-mo-khoa.pdf"))

        # 2) Duplicate-name PDFs in compress_pdf batch get distinct output names (FR-005)
        plain_bytes = plain_pdf.read_bytes()
        b2 = "----AutoSuiteDupCompress"
        body2 = b"".join([
            f"--{b2}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\npdf\r\n".encode("utf-8"),
            f"--{b2}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\ncompress_pdf\r\n".encode("utf-8"),
            f"--{b2}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"same.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + plain_bytes + b"\r\n",
            f"--{b2}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"same.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + plain_bytes + f"\r\n--{b2}--\r\n".encode("utf-8"),
        ])
        r2 = _asgi("POST", "/api/jobs", headers={"content-type": f"multipart/form-data; boundary={b2}"}, body=body2)
        self.assertEqual(r2.status_code, 202)
        jid2 = r2.json()["job_id"]
        snap2 = {}
        for _ in range(120):
            snap2 = _asgi("GET", f"/api/jobs/{jid2}").json()
            if snap2["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(snap2["status"], "review", snap2)
        out_names = [o["final_name"] for o in snap2["outputs"]]
        self.assertEqual(len(out_names), 2)
        self.assertEqual(len(set(n.casefold() for n in out_names)), 2, f"Duplicate output names: {out_names}")

        # 3) Digitally signed PDF is rejected cleanly before OCR (spec.md Edge Case L122)
        signed_pdf = self.tmp_dir / "digitally-signed.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        sig_field = DictionaryObject({
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): NameObject("/Signature1"),
        })
        writer._root_object[NameObject("/AcroForm")] = DictionaryObject({
            NameObject("/SigFlags"): NumberObject(3),
            NameObject("/Fields"): ArrayObject([writer._add_object(sig_field)]),
        })
        with signed_pdf.open("wb") as fh:
            writer.write(fh)
        self.assertTrue(OCRProcessor._has_digital_signature(signed_pdf))
        ocr_proc = OCRProcessor(executable="ocrmypdf")
        with self.assertRaises(ConversionError) as ctx:
            ocr_proc.process(signed_pdf, self.tmp_dir / "signed-ocr.pdf", language="vie")
        self.assertIn("chữ ký số", ctx.exception.message_vi)

    def test_v130_leases_report_metrics_ai_sync_and_consent_gate(self) -> None:
        import os
        import time
        from unittest.mock import patch
        from officeflow import ai_filter, doc_chat
        from officeflow.models import BatchJob
        from officeflow.naming import _clean_stem
        from officeflow.webapp import BoundedJobStore, JobRecord

        # 1) Default OCR language is "vie" (FR-015) and dotted Windows reserved names are neutralized
        self.assertEqual(BatchJob(batch_id="b1", destination=self.tmp_dir).ocr_language, "vie")
        self.assertNotEqual(_clean_stem("CON.1").upper(), "CON.1")
        self.assertFalse(_clean_stem("CON.1").upper().startswith("CON."))

        # 2) Atomic lease + deferred-cancel eviction in BoundedJobStore
        import uuid
        from officeflow.staging import create_batch_staging

        store = BoundedJobStore(max_jobs=4, ttl_seconds=60.0)
        jid_lease = uuid.uuid4().hex
        stg = create_batch_staging(jid_lease)
        marker = stg / "sample.pdf"
        marker.write_bytes(b"%PDF-1.4\n")
        rec = JobRecord(
            job=BatchJob(batch_id=jid_lease, destination=self.tmp_dir, staging_dir=stg),
            created_mono=time.monotonic(),
            last_accessed=time.monotonic(),
            status="review",
        )
        self.assertTrue(store.put(rec))
        self.assertTrue(store.acquire_lease(rec))
        # Cancel while leased defers cleanup until lease releases
        self.assertTrue(store.cancel_or_pop(jid_lease))
        self.assertTrue(marker.exists(), "Staging must stay intact while lease is active")
        store.release_lease(rec)
        self.assertFalse(stg.exists(), "Staging must be cleaned immediately after final lease release")

        # 3) Queued-job cancel inside _run_conversion_worker must NOT self-deadlock
        jid_cancel = uuid.uuid4().hex
        stg2 = create_batch_staging(jid_cancel)
        rec2 = JobRecord(
            job=BatchJob(batch_id=jid_cancel, destination=self.tmp_dir, staging_dir=stg2),
            created_mono=time.monotonic(),
            last_accessed=time.monotonic(),
            status="queued",
        )
        self.assertTrue(webapp._store.put(rec2))
        self.assertTrue(webapp._store.cancel_or_pop(jid_cancel))
        webapp._run_conversion_worker(rec2)
        self.assertIsNone(webapp._store.get(jid_cancel))
        self.assertFalse(stg2.exists())

        # 4) Web report.json reflects succeeded_count, multi-output rows, and edited output names
        two_page = self.tmp_dir / "two-page.pdf"
        _make_multipage_pdf(two_page, count=2)
        b_sp = "----AutoSuiteSplitReport"
        body_sp = b"".join([
            f"--{b_sp}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\npdf\r\n".encode("utf-8"),
            f"--{b_sp}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\nsplit_pdf\r\n".encode("utf-8"),
            f"--{b_sp}\r\nContent-Disposition: form-data; name=\"split_each_page\"\r\n\r\ntrue\r\n".encode("utf-8"),
            f"--{b_sp}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"two-page.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8")
            + two_page.read_bytes()
            + f"\r\n--{b_sp}--\r\n".encode("utf-8"),
        ])
        r_sp = _asgi("POST", "/api/jobs", headers={"content-type": f"multipart/form-data; boundary={b_sp}"}, body=body_sp)
        self.assertEqual(r_sp.status_code, 202, r_sp.text)
        jid_sp = r_sp.json()["job_id"]
        snap_sp = {}
        for _ in range(120):
            snap_sp = _asgi("GET", f"/api/jobs/{jid_sp}").json()
            if snap_sp["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        self.assertEqual(snap_sp["status"], "review", snap_sp)
        self.assertEqual(len(snap_sp["outputs"]), 2)
        out0_id = snap_sp["outputs"][0]["output_id"]
        r_patch = _asgi(
            "PATCH",
            f"/api/jobs/{jid_sp}/outputs",
            json_body={"names": {out0_id: "Trang-dau-tien.pdf"}},
        )
        self.assertEqual(r_patch.status_code, 200, r_patch.text)
        r_rep = _asgi("GET", f"/api/jobs/{jid_sp}/report.json")
        self.assertEqual(r_rep.status_code, 200)
        rep_json = r_rep.json()
        self.assertEqual(rep_json["counts"]["succeeded_count"], 2, rep_json)
        self.assertEqual(len(rep_json["items"]), 2, rep_json)
        self.assertEqual(rep_json["items"][0]["final_name"], "Trang-dau-tien.pdf")
        r_csv = _asgi("GET", f"/api/jobs/{jid_sp}/report.csv")
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("Trang-dau-tien.pdf", r_csv.text)

        # 5) Multi-file Excel ZIP filename uses AutoSuite-Excel.zip
        tbl_pdf = self.tmp_dir / "tbl-zip.pdf"
        _make_table_pdf(tbl_pdf)
        tbl_bytes = tbl_pdf.read_bytes()
        b_xl = "----AutoSuiteXlsxZipName"
        body_xl = b"".join([
            f"--{b_xl}\r\nContent-Disposition: form-data; name=\"target_format\"\r\n\r\nxlsx\r\n".encode("utf-8"),
            f"--{b_xl}\r\nContent-Disposition: form-data; name=\"pdf_operation\"\r\n\r\npdf_to_xlsx\r\n".encode("utf-8"),
            f"--{b_xl}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"x1.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + tbl_bytes + b"\r\n",
            f"--{b_xl}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"x2.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode("utf-8") + tbl_bytes + f"\r\n--{b_xl}--\r\n".encode("utf-8"),
        ])
        r_xl = _asgi("POST", "/api/jobs", headers={"content-type": f"multipart/form-data; boundary={b_xl}"}, body=body_xl)
        self.assertEqual(r_xl.status_code, 202)
        jid_xl = r_xl.json()["job_id"]
        for _ in range(120):
            s_xl = _asgi("GET", f"/api/jobs/{jid_xl}").json()
            if s_xl["status"] in {"review", "failed"}:
                break
            time.sleep(0.1)
        z_xl = _asgi("GET", f"/api/jobs/{jid_xl}/download-zip")
        self.assertEqual(z_xl.status_code, 200)
        self.assertIn("AutoSuite-Excel.zip", z_xl.headers.get("content-disposition", ""))

        # 6) Admin AI key syncs into BOTH doc_chat & ai_filter AND attached docs require cloud_consent
        r_login = _asgi(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123", "remember": True},
        )
        cookie = r_login.headers.get("set-cookie", "").split(";", 1)[0]
        try:
            r_ai = _asgi(
                "PATCH",
                "/api/admin/ai",
                headers={"cookie": cookie},
                json_body={
                    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
                    "model": "gemini-2.5-flash",
                    "api_key": "AIzaSySyncTestKey987654321",
                },
            )
            self.assertEqual(r_ai.status_code, 200, r_ai.text)
            self.assertEqual(ai_filter._get_effective_openai_key(), "AIzaSySyncTestKey987654321")

            pages = [doc_chat.PageChunk(1, "Hop dong bao mat gia tri 500 trieu VND")]
            with patch.dict(os.environ, {"OFFICEFLOW_CLOUD_AI_AUTO": ""}, clear=False), \
                 patch("officeflow.doc_chat._stream_openai") as m_cloud:
                m_cloud.return_value = iter(["cloud-answer"])
                meta_no, iter_no = doc_chat.stream_assistant_reply(
                    "Tom tat hop dong",
                    [],
                    provider="openai",
                    pages=pages,
                    doc_name="secret.pdf",
                    cloud_consent=False,
                )
                list(iter_no)
                m_cloud.assert_not_called()
                self.assertNotEqual(meta_no.get("engine"), "openai")

                meta_yes, iter_yes = doc_chat.stream_assistant_reply(
                    "Tom tat hop dong",
                    [],
                    provider="openai",
                    pages=pages,
                    doc_name="secret.pdf",
                    cloud_consent=True,
                )
                ans_yes = "".join(iter_yes)
                m_cloud.assert_called_once()
                self.assertEqual(meta_yes.get("engine"), "openai")
                self.assertEqual(ans_yes, "cloud-answer")
        finally:
            _asgi("PATCH", "/api/admin/ai", headers={"cookie": cookie}, json_body={"api_key": "__CLEAR__"})
            doc_chat.set_cloud_ai_override(api_key="", base_url="", model="")
            ai_filter.set_cloud_ai_override(api_key="", base_url="")


if __name__ == "__main__":
    unittest.main()
