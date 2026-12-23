"""Essential local PDF toolkit: Merge, Compress, Split/Rotate, and PDF-to-Images.

Designed for lazy import inside worker threads so idle server RSS stays < 45 MB.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import math
from pathlib import Path
import re
import shutil
import tempfile
from typing import Sequence

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from .converter import ConversionError
from .models import IssueCode

_MAX_RENDER_PIXELS = 36_000_000


def _safe_pdfium_scale(page: object, desired_scale: float) -> float:
    try:
        w, h = page.get_size()  # type: ignore[attr-defined]
        w = max(1.0, float(w))
        h = max(1.0, float(h))
        est_px = (w * desired_scale) * (h * desired_scale)
        if est_px > _MAX_RENDER_PIXELS:
            return max(0.25, math.sqrt(_MAX_RENDER_PIXELS / (w * h)))
    except Exception:
        pass
    return desired_scale


@dataclass(slots=True)
class PdfToolOutput:
    path: Path
    suggested_name: str
    page_count: int
    byte_size: int
    detail_label: str = ""


def _parse_page_ranges(raw: str, total_pages: int) -> list[int]:
    """Parse 1-based page specification like '1-3, 5, 8-10' into sorted 0-based indices."""
    text = re.sub(r"\s*-\s*", "-", (raw or "").strip())
    if not text:
        return list(range(total_pages))

    chosen: list[int] = []
    seen: set[int] = set()
    for part in re.split(r"[,;\s]+", text):
        token = part.strip()
        if not token:
            continue
        if token == "-":
            raise ConversionError(
                "Khoảng trang '-' không hợp lệ. Ví dụ đúng: 1-3, 5, 7-9."
            )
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
                if mode == "balanced" and hasattr(doc, "rewrite_images"):
                    try:
                        doc.rewrite_images(
                            dpi_threshold=150,
                            dpi_target=150,
                            quality=82,
                            lossy=True,
                            lossless=True,
                            bitonal=False,
                            color=True,
                            gray=True,
                            set_to_gray=False,
                        )
                    except TypeError:
                        try:
                            doc.rewrite_images(dpi_threshold=150, dpi_target=150, quality=82)
                        except Exception:
                            pass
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
                        bitmap = None
                        pil_img = None
                        try:
                            eff_scale = _safe_pdfium_scale(page, 135.0 / 72.0)
                            eff_dpi = max(36, int(round(eff_scale * 72.0)))
                            bitmap = page.render(scale=eff_scale)
                            raw_img = bitmap.to_pil()
                            pil_img = raw_img if raw_img.mode == "RGB" else raw_img.convert("RGB")
                            if pil_img is not raw_img:
                                raw_img.close()
                            buf = io.BytesIO()
                            pil_img.save(
                                buf,
                                format="JPEG",
                                quality=68,
                                optimize=True,
                                dpi=(eff_dpi, eff_dpi),
                            )
                            jpg_pages.append(buf.getvalue())
                        finally:
                            if pil_img is not None:
                                pil_img.close()
                            if bitmap is not None:
                                bitmap.close()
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
            shutil.copyfile(best_path, output_path)
        else:
            # Already maximally compressed — copy original safely
            shutil.copyfile(source_path, output_path)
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

    try:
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
    except (OSError, PdfReadError, ValueError, KeyError, IndexError) as exc:
        for partial in results:
            try:
                partial.path.unlink(missing_ok=True)
            except OSError:
                pass
        raise ConversionError("Không thể tách hoặc xoay trang cho tệp PDF này.") from exc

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
        from pypdf import PdfReader

        if PdfReader(str(source_path)).is_encrypted:
            raise ConversionError(
                "Tệp PDF đang được bảo vệ bằng mật khẩu. Hãy dùng công cụ 'Khóa / Mở PDF' để gỡ mật khẩu trước khi xuất ảnh."
            )
    except ConversionError:
        raise
    except Exception:
        pass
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
            bitmap = None
            pil_img = None
            try:
                eff_scale = _safe_pdfium_scale(page, scale)
                bitmap = page.render(scale=eff_scale)
                raw_img = bitmap.to_pil()
                pil_img = raw_img if raw_img.mode == "RGB" else raw_img.convert("RGB")
                if pil_img is not raw_img:
                    raw_img.close()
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
            except ConversionError:
                raise
            except Exception as exc:
                raise ConversionError(
                    f"Không thể kết xuất ảnh cho trang {idx + 1} của PDF."
                ) from exc
            finally:
                if pil_img is not None:
                    pil_img.close()
                if bitmap is not None:
                    bitmap.close()
                page.close()
    finally:
        pdf_doc.close()

    return results


def protect_pdf(
    source_path: Path,
    output_path: Path,
    *,
    password: str,
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Encrypt a PDF with AES-256 password protection."""
    pw = (password or "").strip()
    if not pw:
        raise ConversionError("Vui lòng nhập mật khẩu để khóa tệp PDF.")
    if len(pw) > 100:
        raise ConversionError("Mật khẩu bảo vệ PDF tối đa 100 ký tự.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        reader = PdfReader(str(source_path), strict=False)
        if reader.is_encrypted:
            raise ConversionError(
                "Tệp PDF này đã được đặt mật khẩu sẵn. Hãy dùng chức năng Mở khóa trước.",
                IssueCode.PASSWORD_PROTECTED,
            )
        page_count = len(reader.pages)
        if page_count < 1:
            raise ConversionError("PDF không có trang hợp lệ.")
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        try:
            writer.encrypt(pw, algorithm="AES-256")
        except TypeError:
            writer.encrypt(pw)
        with output_path.open("wb") as handle:
            writer.write(handle)
    except ConversionError:
        raise
    except (OSError, PdfReadError, ValueError) as exc:
        raise ConversionError("Không thể đặt mật khẩu cho tệp PDF này.") from exc

    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}-khoa.pdf",
        page_count=page_count,
        byte_size=output_path.stat().st_size,
        detail_label="Đã khóa mật khẩu AES-256",
    )


def unlock_pdf(
    source_path: Path,
    output_path: Path,
    *,
    password: str = "",
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Decrypt a password-protected PDF and save an unlocked copy."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    was_encrypted = False
    try:
        reader = PdfReader(str(source_path), strict=False)
        if reader.is_encrypted:
            was_encrypted = True
            pw = password or ""
            ok = reader.decrypt(pw)
            if not ok:
                raise ConversionError(
                    "Mật khẩu mở khóa PDF không đúng. Vui lòng kiểm tra và thử lại.",
                    IssueCode.PASSWORD_PROTECTED,
                )
        page_count = len(reader.pages)
        if page_count < 1:
            raise ConversionError("PDF không có trang hợp lệ.")
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        with output_path.open("wb") as handle:
            writer.write(handle)
    except ConversionError:
        raise
    except (OSError, PdfReadError, ValueError) as exc:
        raise ConversionError("Không thể mở khóa tệp PDF này.") from exc

    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}-mo-khoa.pdf",
        page_count=page_count,
        byte_size=output_path.stat().st_size,
        detail_label="Đã gỡ mật khẩu PDF" if was_encrypted else "Tệp không có mật khẩu",
    )


def _find_unicode_ttf() -> str | None:
    candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("C:/Windows/Fonts/tahoma.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def stamp_pdf(
    source_path: Path,
    output_path: Path,
    *,
    watermark_text: str = "",
    add_page_numbers: bool = False,
    opacity: float = 0.22,
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Apply diagonal Vietnamese Unicode watermark and/or bottom page numbers to a PDF."""
    import pymupdf as fitz

    wm = (watermark_text or "").strip()[:80]
    if not wm and not add_page_numbers:
        raise ConversionError("Hãy nhập chữ đóng dấu chìm hoặc chọn Đánh số trang.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    font_path = _find_unicode_ttf()
    alpha = max(0.08, min(0.6, float(opacity or 0.22)))

    try:
        doc = fitz.open(str(source_path))
    except Exception as exc:
        raise ConversionError("Không mở được tệp PDF để đóng dấu / đánh số trang.") from exc

    try:
        if doc.is_encrypted:
            raise ConversionError(
                "PDF đang bị khóa mật khẩu. Hãy mở khóa trước khi đóng dấu.",
                IssueCode.PASSWORD_PROTECTED,
            )
        total = len(doc)
        if total < 1:
            raise ConversionError("PDF không có trang hợp lệ.")

        font_obj = fitz.Font(fontfile=font_path) if font_path else fitz.Font("helv")

        for idx in range(total):
            page = doc[idx]
            rect = page.rect
            if wm:
                fontsize = max(20.0, min(54.0, min(rect.width, rect.height) / max(len(wm) * 0.52, 9.0)))
                tw = fitz.TextWriter(rect, opacity=alpha, color=(0.35, 0.42, 0.55))
                text_w = font_obj.text_length(wm, fontsize=fontsize)
                center = fitz.Point(rect.width / 2.0, rect.height / 2.0)
                origin = fitz.Point(center.x - text_w / 2.0, center.y + fontsize * 0.35)
                tw.append(origin, wm, font=font_obj, fontsize=fontsize)
                tw.write_text(page, morph=(center, fitz.Matrix(-38)))

            if add_page_numbers:
                label = f"Trang {idx + 1} / {total}"
                num_size = 10.0
                tw_num = fitz.TextWriter(rect, opacity=0.85, color=(0.28, 0.34, 0.42))
                lbl_w = font_obj.text_length(label, fontsize=num_size)
                pos = fitz.Point((rect.width - lbl_w) / 2.0, rect.height - 18.0)
                tw_num.append(pos, label, font=font_obj, fontsize=num_size)
                tw_num.write_text(page)

        doc.save(str(output_path), garbage=3, deflate=True)
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError("Không thể đóng dấu hoặc đánh số trang cho tệp PDF này.") from exc
    finally:
        doc.close()

    parts: list[str] = []
    if wm:
        parts.append(f'Dấu chìm "{wm}"')
    if add_page_numbers:
        parts.append(f"Đánh số {total} trang")
    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}-dong-dau.pdf",
        page_count=total,
        byte_size=output_path.stat().st_size,
        detail_label=" · ".join(parts),
    )
