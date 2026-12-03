"""End-to-end tests for v0.5 PDF Toolkit (Merge, Compress, Split/Rotate, PDF->Img), HEIC, Ownership & Admin Reset."""

from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile
import time
import unittest
import zipfile

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

import officeflow.auth as auth
import officeflow.webapp as webapp
from tests.test_auth import _req
from tests.test_webapp import _asgi_request, _encode_multipart


def _make_sample_pdf(num_pages: int = 3, heavy: bool = False) -> bytes:
    if heavy:
        imgs = []
        for idx in range(num_pages):
            im = Image.new("RGB", (1400, 1800), (245, 245, 250))
            d = ImageDraw.Draw(im)
            for y in range(60, 1700, 60):
                d.rectangle([80, y, 1320, y + 30], fill=(30 + (y % 180), 90, 180))
            d.text((100, 100), f"HEAVY PAGE {idx + 1}", fill="white")
            imgs.append(im)
        buf = io.BytesIO()
        imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
        return buf.getvalue()

    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=595, height=842)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _wait_job(job_id: str, cookie_token: str | None = None) -> dict:
    for _ in range(100):
        if cookie_token:
            snap = _req("GET", f"/api/jobs/{job_id}", cookie_token=cookie_token).json()
        else:
            snap = _asgi_request("GET", f"/api/jobs/{job_id}").json()
        if snap["status"] in {"review", "failed", "cancelled"}:
            return snap
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not finish in time")


class TestPdfToolkitAndSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_db = os.environ.get("OFFICEFLOW_DB_PATH")
        self._old_secret = os.environ.get("OFFICEFLOW_SESSION_SECRET")
        os.environ["OFFICEFLOW_DB_PATH"] = str(Path(self._tmp.name) / "v05_auth.db")
        os.environ["OFFICEFLOW_SESSION_SECRET"] = "test-secret-v05-at-least-32-chars-0001"
        webapp._auth_service = None

    def tearDown(self) -> None:
        webapp._store.clear_all()
        webapp._auth_service = None
        if self._old_db is None:
            os.environ.pop("OFFICEFLOW_DB_PATH", None)
        else:
            os.environ["OFFICEFLOW_DB_PATH"] = self._old_db
        if self._old_secret is None:
            os.environ.pop("OFFICEFLOW_SESSION_SECRET", None)
        else:
            os.environ["OFFICEFLOW_SESSION_SECRET"] = self._old_secret
        self._tmp.cleanup()

    def test_merge_compress_split_rotate_and_pdf_to_images_end_to_end(self) -> None:
        # 1. Merge 2 PDFs (2 pages + 3 pages = 5 pages)
        body, ctype = _encode_multipart(
            fields={
                "target_format": "pdf",
                "pdf_operation": "merge_pdf",
                "merged_pdf_name": "Hop-nhat.pdf",
            },
            files=[
                ("files", "part1.pdf", _make_sample_pdf(2), "application/pdf"),
                ("files", "part2.pdf", _make_sample_pdf(3), "application/pdf"),
            ],
        )
        res = _asgi_request("POST", "/api/jobs", headers={"Content-Type": ctype}, body=body)
        self.assertEqual(res.status_code, 202)
        snap = _wait_job(res.json()["job_id"])
        self.assertEqual(snap["status"], "review")
        self.assertEqual(len(snap["outputs"]), 1)
        self.assertEqual(snap["outputs"][0]["page_count"], 5)
        self.assertEqual(snap["outputs"][0]["final_name"], "Hop-nhat.pdf")

        # 2. Compress heavy image PDF (strong mode reduces size significantly)
        heavy_pdf = _make_sample_pdf(2, heavy=True)
        body_c, ctype_c = _encode_multipart(
            fields={
                "target_format": "pdf",
                "pdf_operation": "compress_pdf",
                "compress_level": "strong",
            },
            files=[("files", "Ho-so-nang.pdf", heavy_pdf, "application/pdf")],
        )
        res_c = _asgi_request("POST", "/api/jobs", headers={"Content-Type": ctype_c}, body=body_c)
        self.assertEqual(res_c.status_code, 202)
        snap_c = _wait_job(res_c.json()["job_id"])
        self.assertEqual(snap_c["status"], "review")
        self.assertEqual(snap_c["outputs"][0]["page_count"], 2)
        self.assertLessEqual(snap_c["outputs"][0]["byte_size"], len(heavy_pdf))

        # 3. Split & Rotate pages "1, 3" rotated 90 degrees
        body_s, ctype_s = _encode_multipart(
            fields={
                "target_format": "pdf",
                "pdf_operation": "split_pdf",
                "page_ranges": "1, 3",
                "rotation": "90",
            },
            files=[("files", "Tai-lieu-3-trang.pdf", _make_sample_pdf(3), "application/pdf")],
        )
        res_s = _asgi_request("POST", "/api/jobs", headers={"Content-Type": ctype_s}, body=body_s)
        self.assertEqual(res_s.status_code, 202)
        jid_s = res_s.json()["job_id"]
        snap_s = _wait_job(jid_s)
        self.assertEqual(snap_s["outputs"][0]["page_count"], 2)
        dl_s = _asgi_request(
            "GET", f"/api/jobs/{jid_s}/download?output_id={snap_s['outputs'][0]['output_id']}"
        )
        self.assertEqual(dl_s.status_code, 200)
        reader_s = PdfReader(io.BytesIO(dl_s.content))
        self.assertEqual(len(reader_s.pages), 2)
        self.assertEqual(reader_s.pages[0].get("/Rotate"), 90)

        # 4. PDF -> Images (PNG) + inline image preview + ZIP download
        body_i, ctype_i = _encode_multipart(
            fields={
                "target_format": "img",
                "pdf_operation": "pdf_to_img",
                "image_format": "png",
            },
            files=[("files", "Slide.pdf", _make_sample_pdf(2), "application/pdf")],
        )
        res_i = _asgi_request("POST", "/api/jobs", headers={"Content-Type": ctype_i}, body=body_i)
        self.assertEqual(res_i.status_code, 202)
        jid_i = res_i.json()["job_id"]
        snap_i = _wait_job(jid_i)
        self.assertEqual(len(snap_i["outputs"]), 2)
        self.assertTrue(snap_i["outputs"][0]["final_name"].endswith(".png"))

        view_img = _asgi_request(
            "GET", f"/api/jobs/{jid_i}/outputs/{snap_i['outputs'][0]['output_id']}/view"
        )
        self.assertEqual(view_img.status_code, 200)
        self.assertEqual(view_img.headers.get("content-type"), "image/png")
        self.assertTrue(view_img.content.startswith(b"\x89PNG"))

        zip_img = _asgi_request("GET", f"/api/jobs/{jid_i}/download-zip")
        self.assertEqual(zip_img.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_img.content)) as zf:
            self.assertEqual(len(zf.namelist()), 2)

    def test_job_ownership_isolation_default_admin_warning_and_admin_reset_password(self) -> None:
        svc = webapp._get_auth_service()
        svc.ensure_default_admin()

        # Login as seeded Admin -> using_default_password should be True
        adm_login = _req(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "admin", "password": "Admin@123"},
        )
        self.assertEqual(adm_login.status_code, 200)
        adm_tok = adm_login.cookie_value(auth.COOKIE_NAME)
        adm_list = _req("GET", "/api/admin/users", cookie_token=adm_tok)
        self.assertTrue(adm_list.json()["using_default_password"])

        # Register User A and User B
        reg_a = _req(
            "POST",
            "/api/auth/register",
            json_body={
                "username": "user_alpha",
                "email": "alpha@example.com",
                "password": "Password1",
                "confirm_password": "Password1",
            },
        )
        reg_b = _req(
            "POST",
            "/api/auth/register",
            json_body={
                "username": "user_beta",
                "email": "beta@example.com",
                "password": "Password2",
                "confirm_password": "Password2",
            },
        )
        tok_a = reg_a.cookie_value(auth.COOKIE_NAME)
        tok_b = reg_b.cookie_value(auth.COOKIE_NAME)
        uid_b = reg_b.json()["user"]["id"]

        # User A creates a PDF job
        body, ctype = _encode_multipart(
            fields={"target_format": "pdf", "pdf_operation": "compress_pdf"},
            files=[("files", "secret.pdf", _make_sample_pdf(1), "application/pdf")],
        )
        job_a = _req("POST", "/api/jobs", raw_body=body, content_type=ctype, cookie_token=tok_a)
        self.assertEqual(job_a.status_code, 202)
        jid = job_a.json()["job_id"]
        _wait_job(jid, cookie_token=tok_a)

        # Guest -> 401; User B -> 403; User A -> 200; Admin -> 200
        self.assertEqual(_req("GET", f"/api/jobs/{jid}").status_code, 401)
        self.assertEqual(_req("GET", f"/api/jobs/{jid}", cookie_token=tok_b).status_code, 403)
        self.assertEqual(_req("GET", f"/api/jobs/{jid}", cookie_token=tok_a).status_code, 200)
        self.assertEqual(_req("GET", f"/api/jobs/{jid}", cookie_token=adm_tok).status_code, 200)

        # Non-Admin cannot reset password (403); Admin resets User B password successfully
        self.assertEqual(
            _req("POST", f"/api/admin/users/{uid_b}/reset-password", cookie_token=tok_a).status_code,
            403,
        )
        reset_res = _req(
            "POST", f"/api/admin/users/{uid_b}/reset-password", cookie_token=adm_tok
        )
        self.assertEqual(reset_res.status_code, 200)
        temp_pw = reset_res.json()["temporary_password"]
        self.assertGreaterEqual(len(temp_pw), 6)

        # User B logs in with the new temporary password
        b_login = _req(
            "POST",
            "/api/auth/login",
            json_body={"identifier": "beta@example.com", "password": temp_pw},
        )
        self.assertEqual(b_login.status_code, 200)


if __name__ == "__main__":
    unittest.main()
