"""Essential local PDF toolkit: Merge, Compress, Split/Rotate, and PDF-to-Images.

Designed for lazy import inside worker threads so idle server RSS stays < 45 MB.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import re
import tempfile
from typing import Sequence

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from .converter import ConversionError
from .models import IssueCode


@dataclass(slots=True)
class PdfToolOutput:
    path: Path
    suggested_name: str
    page_count: int
    byte_size: int
    detail_label: str = ""


def _parse_page_ranges(raw: str, total_pages: int) -> list[int]:
    """Parse 1-based page specification like '1-3, 5, 8-10' into sorted 0-based indices."""
    text = (raw or "").strip()
    if not text:
        return list(range(total_pages))

    chosen: list[int] = []
    seen: set[int] = set()
    for part in re.split(r"[,;\s]+", text):
        token = part.strip()
        if not token:
            continue
        if "-" in token:
            pieces = token.split("-", 1)
            try:
                start = int(pieces[0].strip()) if pieces[0].strip() else 1
                end = int(pieces[1].strip()) if pieces[1].strip() else total_pages
            except ValueError as exc:
                raise ConversionError(
                    f"Khoảng trang '{token}' không hợp lệ. Ví dụ đúng: 1-3, 5, 7-9."
                ) from exc
            if start < 1 or end < 1 or start > total_pages or end > total_pages or start > end:
                raise ConversionError(
                    f"Khoảng trang '{token}' nằm ngoài phạm vi tài liệu (1–{total_pages})."
                )
            for p in range(start - 1, end):
                if p not in seen:
                    seen.add(p)
                    chosen.append(p)
        else:
            try:
                idx = int(token)
            except ValueError as exc:
                raise ConversionError(
                    f"Số trang '{token}' không hợp lệ. Ví dụ đúng: 1-3, 5, 7-9."
                ) from exc
            if idx < 1 or idx > total_pages:
                raise ConversionError(
                    f"Trang {idx} nằm ngoài phạm vi tài liệu (1–{total_pages})."
                )
            if (idx - 1) not in seen:
                seen.add(idx - 1)
                chosen.append(idx - 1)

    if not chosen:
        raise ConversionError("Không có trang hợp lệ nào được chọn.")
    return chosen


def merge_pdfs(
    pdf_paths: Sequence[Path],
    output_path: Path,
    *,
    suggested_name: str = "PDF-gop.pdf",
) -> PdfToolOutput:
    """Merge 2+ PDF files in order into one PDF."""
    if not pdf_paths:
        raise ConversionError("Cần ít nhất một tệp PDF để ghép.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    total_pages = 0
    try:
        for path in pdf_paths:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                raise ConversionError(
                    f"Tệp '{path.name}' đang bị khóa mật khẩu.",
                    IssueCode.PASSWORD_PROTECTED,
                )
            for page in reader.pages:
                writer.add_page(page)
                total_pages += 1
        if total_pages < 1:
            raise ConversionError("Không có trang hợp lệ để ghép PDF.")
        with output_path.open("wb") as handle:
            writer.write(handle)
    except ConversionError:
        raise
    except (OSError, PdfReadError, ValueError) as exc:
        raise ConversionError("Không thể ghép các tệp PDF đã chọn.") from exc

    size = output_path.stat().st_size
    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name,
        page_count=total_pages,
        byte_size=size,
        detail_label=f"Đã ghép {len(pdf_paths)} PDF ({total_pages} trang)",
    )


def compress_pdf(
    source_path: Path,
    output_path: Path,
    *,
    level: str = "balanced",
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Compress a PDF file locally ('balanced' preserves vectors/text, 'strong' aggressively reduces size)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    orig_size = source_path.stat().st_size
    mode = (level or "balanced").strip().lower()
    if mode not in {"balanced", "strong"}:
        mode = "balanced"

    try:
        reader = PdfReader(str(source_path), strict=False)
        if reader.is_encrypted:
            raise ConversionError(
                "PDF đang bị khóa mật khẩu nên không thể nén.",
                IssueCode.PASSWORD_PROTECTED,
            )
        page_count = len(reader.pages)
        if page_count < 1:
            raise ConversionError("PDF không có trang hợp lệ.")
    except ConversionError:
        raise
    except (OSError, PdfReadError, ValueError) as exc:
        raise ConversionError("Không đọc được tệp PDF nguồn để nén.") from exc

    candidates: list[Path] = []
    with tempfile.TemporaryDirectory(
        prefix="cmp-", dir=output_path.parent, ignore_cleanup_errors=True
    ) as work_str:
        work_dir = Path(work_str)

        # Candidate 1: PyMuPDF lossless garbage-collection + deflate + image stream optimization
        try:
            import pymupdf as fitz

            c1 = work_dir / "fitz-balanced.pdf"
            doc = fitz.open(str(source_path))
            try:
                if mode == "balanced":
                    # Downsample only very large embedded images (> 1800 px) while keeping text crisp
                    for page in doc:
                        for info in page.get_images(full=True):
                            xref = info[0]
                            w, h = info[2], info[3]
                            if max(w, h) > 1800:
                                try:
                                    pix = fitz.Pixmap(doc, xref)
                                    if pix.n - pix.alpha > 3:
                                        pix = fitz.Pixmap(fitz.csRGB, pix)
                                    if pix.alpha:
                                        pix = fitz.Pixmap(pix, 0)
                                    from PIL import Image

                                    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                                    im.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                                    buf = io.BytesIO()
                                    im.save(buf, format="JPEG", quality=82, optimize=True)
                                    doc.update_stream(xref, buf.getvalue())
                                except Exception:
                                    pass
                doc.save(
                    str(c1),
                    garbage=4,
                    deflate=True,
                    clean=True,
                )
            finally:
                doc.close()
            if c1.is_file() and c1.stat().st_size > 0:
                candidates.append(c1)
        except Exception:
            pass

        # Candidate 2: pypdf stream compression + duplicate object removal
        try:
            c2 = work_dir / "pypdf-compressed.pdf"
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            for page in writer.pages:
                try:
                    page.compress_content_streams(level=9)
                except Exception:
                    pass
            try:
                writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
            except TypeError:
                try:
                    writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
                except Exception:
                    pass
            except Exception:
                pass
            with c2.open("wb") as handle:
                writer.write(handle)
            if c2.is_file() and c2.stat().st_size > 0:
                candidates.append(c2)
        except Exception:
            pass

        # Candidate 3 (for 'strong' mode): Render pages at ~135 DPI JPEG quality 68 -> img2pdf
        if mode == "strong":
            try:
                import img2pdf
                import pypdfium2 as pdfium

                c3 = work_dir / "strong-compact.pdf"
                pdf_doc = pdfium.PdfDocument(str(source_path))
                jpg_pages: list[bytes] = []
                try:
                    for idx in range(len(pdf_doc)):
                        page = pdf_doc[idx]
                        try:
                            bitmap = page.render(scale=135.0 / 72.0)
                            pil_img = bitmap.to_pil().convert("RGB")
                            buf = io.BytesIO()
                            pil_img.save(buf, format="JPEG", quality=68, optimize=True)
                            jpg_pages.append(buf.getvalue())
                        finally:
                            page.close()
                finally:
                    pdf_doc.close()
                if jpg_pages:
                    with c3.open("wb") as out_stream:
                        img2pdf.convert(jpg_pages, outputstream=out_stream)
                    if c3.is_file() and c3.stat().st_size > 0:
                        candidates.append(c3)
            except Exception:
                pass

        # Pick the smallest valid PDF (never return a file bigger than source)
        best_path: Path | None = None
        best_size = orig_size
        for cand in candidates:
            try:
                sz = cand.stat().st_size
                if sz > 0 and sz < best_size:
                    check = PdfReader(str(cand), strict=False)
                    if len(check.pages) == page_count:
                        best_path = cand
                        best_size = sz
            except Exception:
                continue

        if best_path is not None:
            output_path.write_bytes(best_path.read_bytes())
        else:
            # Already maximally compressed — copy original safely
            output_path.write_bytes(source_path.read_bytes())
            best_size = orig_size

    saved_pct = round(max(0.0, (1.0 - best_size / max(orig_size, 1)) * 100.0), 1)
    detail = (
        f"Giảm {saved_pct}% dung lượng"
        if saved_pct >= 1.0
        else "Tệp đã tối ưu sẵn (giữ nguyên chất lượng)"
    )
    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}-nen.pdf",
        page_count=page_count,
        byte_size=best_size,
        detail_label=detail,
    )


def split_or_rotate_pdf(
    source_path: Path,
    output_dir: Path,
    *,
    page_ranges: str = "",
    rotation: int = 0,
    split_each_page: bool = False,
    base_stem: str | None = None,
) -> list[PdfToolOutput]:
    """Extract chosen page ranges, optionally rotate pages, or split every page into separate PDFs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rot = int(rotation or 0) % 360
    if rot not in {0, 90, 180, 270}:
        rot = 0

    try:
        reader = PdfReader(str(source_path), strict=False)
        if reader.is_encrypted:
            raise ConversionError(
                "PDF đang bị khóa mật khẩu.", IssueCode.PASSWORD_PROTECTED
            )
        total_pages = len(reader.pages)
        if total_pages < 1:
            raise ConversionError("PDF không có trang hợp lệ.")
    except ConversionError:
        raise
    except (OSError, PdfReadError, ValueError) as exc:
        raise ConversionError("Không đọc được tệp PDF nguồn.") from exc

    indices = _parse_page_ranges(page_ranges, total_pages)
    stem = base_stem or source_path.stem
    results: list[PdfToolOutput] = []

    if split_each_page and len(indices) > 1:
        for order, page_idx in enumerate(indices, start=1):
            writer = PdfWriter()
            page = reader.pages[page_idx]
            if rot:
                page.rotate(rot)
            writer.add_page(page)
            out_file = output_dir / f"page-{order:04d}.pdf"
            with out_file.open("wb") as handle:
                writer.write(handle)
            results.append(
                PdfToolOutput(
                    path=out_file,
                    suggested_name=f"{stem}-trang-{page_idx + 1}.pdf",
                    page_count=1,
                    byte_size=out_file.stat().st_size,
                    detail_label=f"Trang {page_idx + 1}" + (f" · Xoay {rot}°" if rot else ""),
                )
            )
        return results

    writer = PdfWriter()
    for page_idx in indices:
        page = reader.pages[page_idx]
        if rot:
            page.rotate(rot)
        writer.add_page(page)
    out_file = output_dir / "extracted.pdf"
    with out_file.open("wb") as handle:
        writer.write(handle)

    label_parts = [f"{len(indices)}/{total_pages} trang"]
    if rot:
        label_parts.append(f"Xoay {rot}°")
    suffix = "-xoay" if (rot and not page_ranges.strip()) else "-tach"
    results.append(
        PdfToolOutput(
            path=out_file,
            suggested_name=f"{stem}{suffix}.pdf",
            page_count=len(indices),
            byte_size=out_file.stat().st_size,
            detail_label=" · ".join(label_parts),
        )
    )
    return results


def pdf_to_images(
    source_path: Path,
    output_dir: Path,
    *,
    image_format: str = "png",
    dpi: int = 200,
    base_stem: str | None = None,
) -> list[PdfToolOutput]:
    """Render every page of a PDF into crisp PNG or JPEG images."""
    import pypdfium2 as pdfium

    fmt = "jpg" if (image_format or "png").strip().lower() in {"jpg", "jpeg"} else "png"
    pil_fmt = "JPEG" if fmt == "jpg" else "PNG"
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = base_stem or source_path.stem
    scale = max(72, min(300, int(dpi or 200))) / 72.0

    results: list[PdfToolOutput] = []
    try:
        pdf_doc = pdfium.PdfDocument(str(source_path))
    except Exception as exc:
        raise ConversionError("Không mở được PDF để xuất ảnh.") from exc

    try:
        total = len(pdf_doc)
        if total < 1:
            raise ConversionError("PDF không có trang để xuất ảnh.")
        for idx in range(total):
            page = pdf_doc[idx]
            try:
                bitmap = page.render(scale=scale)
                pil_img = bitmap.to_pil().convert("RGB")
                out_file = output_dir / f"page-{idx + 1:04d}.{fmt}"
                if pil_fmt == "JPEG":
                    pil_img.save(out_file, format="JPEG", quality=92, optimize=True)
                else:
                    pil_img.save(out_file, format="PNG", optimize=True)
                results.append(
                    PdfToolOutput(
                        path=out_file,
                        suggested_name=(
                            f"{stem}.{fmt}" if total == 1 else f"{stem}-trang-{idx + 1}.{fmt}"
                        ),
                        page_count=1,
                        byte_size=out_file.stat().st_size,
                        detail_label=f"Ảnh {fmt.upper()} · {pil_img.width}×{pil_img.height}px",
                    )
                )
            finally:
                page.close()
    finally:
        pdf_doc.close()

    return results
