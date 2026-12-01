"""Integration tests against local LibreOffice and OCRmyPDF/Tesseract using synthetic samples."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from officeflow.ai_filter import extract_pdf_excerpt
from officeflow.converter import LibreOfficeConverter, find_libreoffice
from officeflow.ocr import OCRProcessor, find_ocrmypdf, find_tesseract

SYNTHETIC_DIR = Path(__file__).resolve().parents[1] / "sample-documents" / "synthetic"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestIntegrationConverters(unittest.TestCase):
    @unittest.skipUnless(find_libreoffice(), "LibreOffice is required for Office integration tests")
    def test_libreoffice_converts_docx_xlsx_and_excludes_hidden_pptx_slide(self) -> None:
        converter = LibreOfficeConverter()
        docx = SYNTHETIC_DIR / "Bao-cao-hanh-chinh-2026.docx"
        xlsx = SYNTHETIC_DIR / "Bang-ke-chi-phi-2026.xlsx"
        pptx = SYNTHETIC_DIR / "Trinh-chieu-ke-hoach-2026.pptx"
        before = {p: _sha256(p) for p in (docx, xlsx, pptx)}

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            res_docx = converter.convert_to_pdf(docx, out_dir / "docx")
            res_xlsx = converter.convert_to_pdf(xlsx, out_dir / "xlsx")
            res_pptx = converter.convert_to_pdf(pptx, out_dir / "pptx")

            self.assertEqual(res_docx.page_count, 1)
            self.assertEqual(res_xlsx.page_count, 2)
            self.assertEqual(res_pptx.page_count, 1)
            self.assertIn("2026", extract_pdf_excerpt(res_docx.pdf_path))

        for p, digest in before.items():
            self.assertEqual(_sha256(p), digest)

    @unittest.skipUnless(
        find_ocrmypdf() and find_tesseract(),
        "OCRmyPDF and Tesseract are required for OCR integration tests",
    )
    def test_ocrmypdf_adds_vietnamese_searchable_text_to_scan_pdf_and_png(self) -> None:
        processor = OCRProcessor()
        scan_pdf = SYNTHETIC_DIR / "Ho-so-scan-2-trang.pdf"
        scan_png = SYNTHETIC_DIR / "Giay-de-nghi-thanh-toan.png"
        before = {p: _sha256(p) for p in (scan_pdf, scan_png)}

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            res_pdf = processor.process(scan_pdf, out_dir / "scan.pdf", language="vie")
            res_png = processor.process(scan_png, out_dir / "img.pdf", language="vie")

            self.assertEqual(res_pdf.page_count, 2)
            self.assertGreater(res_pdf.searchable_text_chars or 0, 20)
            self.assertEqual(res_png.page_count, 1)
            self.assertGreater(res_png.searchable_text_chars or 0, 20)
            self.assertIn("2026", extract_pdf_excerpt(res_png.pdf_path))

        for p, digest in before.items():
            self.assertEqual(_sha256(p), digest)

    @unittest.skipUnless(find_libreoffice(), "LibreOffice is required for legacy Word/RTF tests")
    def test_libreoffice_converts_legacy_html_doc_and_rtf_to_pdf(self) -> None:
        converter = LibreOfficeConverter()
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            html_doc = t / "Bieu-mau-hanh-chinh.doc"
            html_doc.write_text(
                "<html><head><meta charset='utf-8'></head><body><h1>Báo cáo 2026</h1><p>Chuyển Word sang PDF thành công.</p></body></html>",
                encoding="utf-8",
            )
            rtf_file = t / "Cong-van.rtf"
            rtf_file.write_text(
                r"{\rtf1\ansi\deff0 {\fonttbl {\f0 Times New Roman;}} \f0\fs24 Cong van 2026}",
                encoding="utf-8",
            )
            res_doc = converter.convert_to_pdf(html_doc, t / "out_doc")
            res_rtf = converter.convert_to_pdf(rtf_file, t / "out_rtf")
            self.assertEqual(res_doc.page_count, 1)
            self.assertEqual(res_rtf.page_count, 1)

    @unittest.skipUnless(
        find_ocrmypdf() and find_tesseract(),
        "OCRmyPDF and Tesseract are required for A4 scan normalization tests",
    )
    def test_scan_images_normalize_to_clean_a4_pdf_for_webp_tiny_and_landscape(self) -> None:
        from PIL import Image, ImageDraw
        from pypdf import PdfReader

        processor = OCRProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            # 1. Tiny portrait WebP with alpha -> must produce standard A4 Portrait (~595x842 pt), not a postage stamp!
            tiny_webp = t / "tiny.webp"
            im_p = Image.new("RGBA", (320, 460), (255, 255, 255, 220))
            ImageDraw.Draw(im_p).text((30, 80), "HOA DON WEBP 2026", fill=(0, 0, 0, 255))
            im_p.save(tiny_webp, format="WEBP")

            res_p = processor.process(tiny_webp, t / "tiny.pdf", language="vie+eng")
            self.assertEqual(res_p.page_count, 1)
            mb_p = PdfReader(str(res_p.pdf_path)).pages[0].mediabox
            self.assertAlmostEqual(float(mb_p.width), 595.28, delta=15.0)
            self.assertAlmostEqual(float(mb_p.height), 841.89, delta=15.0)

            # 2. Wide landscape photo -> must produce standard A4 Landscape (~842x595 pt)
            wide_jpg = t / "wide.jfif"
            im_l = Image.new("RGB", (1800, 900), "white")
            ImageDraw.Draw(im_l).text((120, 200), "BANG KE NGANG 2026", fill="black")
            im_l.save(wide_jpg, format="JPEG")

            res_l = processor.process(wide_jpg, t / "wide.pdf", language="vie+eng")
            self.assertEqual(res_l.page_count, 1)
            mb_l = PdfReader(str(res_l.pdf_path)).pages[0].mediabox
            self.assertAlmostEqual(float(mb_l.width), 841.89, delta=15.0)
            self.assertAlmostEqual(float(mb_l.height), 595.28, delta=15.0)


if __name__ == "__main__":
    unittest.main()
