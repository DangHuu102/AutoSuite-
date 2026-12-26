"""Essential local PDF toolkit: Merge, Compress, Split/Rotate, and PDF-to-Images.

Designed for lazy import inside worker threads so idle server RSS stays < 45 MB.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any, Sequence
import unicodedata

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
    preview_blocks: list[dict[str, Any]] = field(default_factory=list)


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
                    "Một tệp PDF trong danh sách đang bị khóa mật khẩu. Hãy mở khóa trước khi ghép.",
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
                if hasattr(doc, "rewrite_images"):
                    rw_dpi_thresh = 130 if mode == "strong" else 165
                    rw_dpi_target = 100 if mode == "strong" else 150
                    rw_quality = 65 if mode == "strong" else 82
                    try:
                        doc.rewrite_images(
                            dpi_threshold=rw_dpi_thresh,
                            dpi_target=rw_dpi_target,
                            quality=rw_quality,
                            lossy=True,
                            lossless=True,
                            bitonal=False,
                            color=True,
                            gray=True,
                            set_to_gray=False,
                        )
                    except TypeError:
                        try:
                            doc.rewrite_images(
                                dpi_threshold=rw_dpi_thresh,
                                dpi_target=rw_dpi_target,
                                quality=rw_quality,
                            )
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

        # Candidate 2: pypdf stream compression + duplicate object removal (preserve outlines/forms)
        try:
            c2 = work_dir / "pypdf-compressed.pdf"
            writer = PdfWriter()
            try:
                writer.clone_from(reader)
            except Exception:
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
                jpg_paths: list[str] = []
                try:
                    for idx in range(len(pdf_doc)):
                        page = pdf_doc[idx]
                        bitmap = None
                        pil_img = None
                        try:
                            eff_scale = _safe_pdfium_scale(page, 135.0 / 72.0)
                            eff_dpi = max(18, int(round(eff_scale * 72.0)))
                            bitmap = page.render(scale=eff_scale)
                            raw_img = bitmap.to_pil()
                            pil_img = raw_img if raw_img.mode == "RGB" else raw_img.convert("RGB")
                            if pil_img is not raw_img:
                                raw_img.close()
                            jpg_file = work_dir / f"p-{idx + 1:04d}.jpg"
                            pil_img.save(
                                jpg_file,
                                format="JPEG",
                                quality=68,
                                optimize=True,
                                dpi=(eff_dpi, eff_dpi),
                            )
                            jpg_paths.append(str(jpg_file))
                        finally:
                            if pil_img is not None:
                                pil_img.close()
                            if bitmap is not None:
                                bitmap.close()
                            page.close()
                finally:
                    pdf_doc.close()
                if jpg_paths:
                    with c3.open("wb") as out_stream:
                        img2pdf.convert(jpg_paths, outputstream=out_stream)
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
    page_plan: list[dict[str, int]] | None = None,
    base_stem: str | None = None,
) -> list[PdfToolOutput]:
    """Extract chosen page ranges, rotate pages, apply a visual page plan, or split into separate PDFs."""
    if page_plan:
        return organize_pdf_pages(
            source_path,
            output_dir,
            page_plan=page_plan,
            base_stem=base_stem,
        )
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
            if len(indices) > 100:
                raise ConversionError(
                    "Tách lẻ từng trang hỗ trợ tối đa 100 trang mỗi lần. Hãy nhập khoảng trang nhỏ hơn (VD: 1-50)."
                )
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

        if PdfReader(str(source_path), strict=False).is_encrypted:
            raise ConversionError(
                "Tệp PDF đang được bảo vệ bằng mật khẩu. Hãy dùng công cụ 'Khóa / Mở PDF' để gỡ mật khẩu trước khi xuất ảnh.",
                IssueCode.PASSWORD_PROTECTED,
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
        if total > 100:
            raise ConversionError(
                f"Xuất PDF sang ảnh hỗ trợ tối đa 100 trang mỗi lần (tệp có {total} trang). Hãy dùng 'Tách PDF' để tách khoảng trang trước."
            )
        for idx in range(total):
            page = pdf_doc[idx]
            bitmap = None
            pil_img = None
            try:
                eff_scale = _safe_pdfium_scale(page, scale)
                eff_dpi = max(72, int(round(eff_scale * 72.0)))
                bitmap = page.render(scale=eff_scale)
                raw_img = bitmap.to_pil()
                pil_img = raw_img if raw_img.mode == "RGB" else raw_img.convert("RGB")
                if pil_img is not raw_img:
                    raw_img.close()
                out_file = output_dir / f"page-{idx + 1:04d}.{fmt}"
                if pil_fmt == "JPEG":
                    pil_img.save(out_file, format="JPEG", quality=92, optimize=True, dpi=(eff_dpi, eff_dpi))
                else:
                    pil_img.save(out_file, format="PNG", optimize=True, dpi=(eff_dpi, eff_dpi))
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
    except Exception:
        for partial in results:
            try:
                partial.path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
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
    pw = password or ""
    if not pw.strip():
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
        try:
            writer.append(reader)
        except Exception:
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
        try:
            writer.encrypt(pw, algorithm="AES-256")
        except (TypeError, NotImplementedError):
            writer.encrypt(pw)
        with output_path.open("wb") as handle:
            writer.write(handle)
    except ConversionError:
        raise
    except Exception as exc:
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
        try:
            writer.append(reader)
        except Exception:
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
        with output_path.open("wb") as handle:
            writer.write(handle)
    except ConversionError:
        raise
    except Exception as exc:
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
        Path("/usr/share/fonts/noto/NotoSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    fc_match = shutil.which("fc-match")
    if fc_match:
        for query in ("Noto Sans:lang=vi", "DejaVu Sans:lang=vi", "Liberation Sans:lang=vi"):
            try:
                proc = subprocess.run(
                    [fc_match, "-f", "%{file}", query],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                found = (proc.stdout or "").strip()
                if found and Path(found).is_file():
                    return found
            except Exception:
                continue
    return None


def _normalize_page_rotation(page: Any) -> None:
    """Bake any /Rotate 90/180/270 into page content so overlays align cleanly in visual coords."""
    if getattr(page, "rotation", 0):
        page.remove_rotation()
        page.wrap_contents()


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

    wm = unicodedata.normalize("NFC", (watermark_text or "").strip())[:80]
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
            _normalize_page_rotation(page)
            rect = page.rect
            if wm:
                unit_w = max(0.5, font_obj.text_length(wm, fontsize=1.0))
                diag_budget = math.hypot(rect.width, rect.height) * 0.68
                fontsize = max(10.0, min(52.0, diag_budget / unit_w, min(rect.width, rect.height) * 0.14))
                tw = fitz.TextWriter(rect, opacity=alpha, color=(0.35, 0.42, 0.55))
                text_w = font_obj.text_length(wm, fontsize=fontsize)
                center = fitz.Point(rect.x0 + rect.width / 2.0, rect.y0 + rect.height / 2.0)
                origin = fitz.Point(center.x - text_w / 2.0, center.y + fontsize * 0.35)
                tw.append(origin, wm, font=font_obj, fontsize=fontsize)
                tw.write_text(page, morph=(center, fitz.Matrix(-38)))

            if add_page_numbers:
                label = f"Trang {idx + 1} / {total}"
                num_size = 10.0
                tw_num = fitz.TextWriter(rect, opacity=0.85, color=(0.28, 0.34, 0.42))
                lbl_w = font_obj.text_length(label, fontsize=num_size)
                pos = fitz.Point(rect.x0 + (rect.width - lbl_w) / 2.0, rect.y1 - 18.0)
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


def render_pdf_thumbnails(
    source_path: Path,
    *,
    max_pages: int = 36,
    thumb_width: int = 160,
) -> dict[str, Any]:
    """Render lightweight JPEG page thumbnails for the visual PDF Page Organizer."""
    import base64
    import pymupdf as fitz
    from PIL import Image

    try:
        doc = fitz.open(str(source_path))
    except Exception as exc:
        raise ConversionError("Không mở được tệp PDF để tạo ảnh xem trước trang.") from exc

    try:
        if doc.is_encrypted:
            raise ConversionError(
                "Tệp PDF đang bị khóa mật khẩu. Hãy gỡ mật khẩu trước khi sắp xếp trang.",
                IssueCode.PASSWORD_PROTECTED,
            )
        total = len(doc)
        if total < 1:
            raise ConversionError("Tệp PDF không có trang hợp lệ.")
        limit = min(total, max(1, min(60, int(max_pages or 36))))
        target_w = max(80, min(260, int(thumb_width or 160)))
        thumbs: list[dict[str, Any]] = []
        for idx in range(limit):
            page = doc[idx]
            rect = page.rect
            max_dim = max(rect.width, rect.height, 1.0)
            scale = min(1.5, max(0.12, target_w / max(rect.width, 1.0), 1.0 * (target_w * 1.6) / max_dim if max_dim > rect.width * 2 else 0.0))
            if rect.height * scale > 480:
                scale = max(0.08, 480.0 / max(rect.height, 1.0))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
            if pix.width < 1 or pix.height < 1:
                continue
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=70, optimize=True)
            img.close()
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            thumbs.append(
                {
                    "page": idx + 1,
                    "width": round(rect.width),
                    "height": round(rect.height),
                    "data_url": f"data:image/jpeg;base64,{b64}",
                }
            )
        return {
            "total_pages": total,
            "rendered_pages": len(thumbs),
            "truncated": total > limit,
            "pages": thumbs,
        }
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError("Không thể tạo ảnh thu nhỏ các trang PDF.") from exc
    finally:
        doc.close()


def organize_pdf_pages(
    source_path: Path,
    output_dir: Path,
    *,
    page_plan: list[dict[str, int]],
    base_stem: str | None = None,
) -> list[PdfToolOutput]:
    """Reorder, keep/delete, and rotate individual PDF pages according to a visual page plan."""
    if not page_plan or not isinstance(page_plan, list):
        raise ConversionError("Danh sách trang cần giữ đang trống.")
    if len(page_plan) > 500:
        raise ConversionError("Quá giới hạn 500 trang trong một lần sắp xếp.")

    output_dir.mkdir(parents=True, exist_ok=True)
    stem = base_stem or source_path.stem
    try:
        reader = PdfReader(str(source_path), strict=False)
    except Exception as exc:
        raise ConversionError("Không đọc được tệp PDF để sắp xếp trang.") from exc

    if reader.is_encrypted:
        raise ConversionError(
            "PDF đang có mật khẩu bảo vệ. Hãy mở khóa trước khi sắp xếp trang.",
            IssueCode.PASSWORD_PROTECTED,
        )
    total = len(reader.pages)
    if total < 1:
        raise ConversionError("Tệp PDF không có trang hợp lệ.")

    writer = PdfWriter()
    rotated_count = 0
    kept_pages: list[int] = []
    for item in page_plan:
        if not isinstance(item, dict):
            continue
        try:
            pno = int(item.get("page", 0))
            rot = int(item.get("rotate", 0)) % 360
        except (TypeError, ValueError) as exc:
            raise ConversionError("Dữ liệu thứ tự trang không hợp lệ.") from exc
        if pno < 1 or pno > total:
            raise ConversionError(f"Trang {pno} vượt quá tổng số {total} trang của tệp PDF.")
        if rot not in {0, 90, 180, 270}:
            rot = 0
        writer.add_page(reader.pages[pno - 1])
        if rot:
            writer.pages[-1].rotate(rot)
            rotated_count += 1
        kept_pages.append(pno)

    if not kept_pages:
        raise ConversionError("Hãy giữ lại ít nhất 1 trang PDF trước khi xuất.")

    out_file = output_dir / "organized.pdf"
    with out_file.open("wb") as fh:
        writer.write(fh)

    detail = f"Đã sắp xếp {len(kept_pages)}/{total} trang"
    if rotated_count:
        detail += f" · xoay {rotated_count} trang"
    return [
        PdfToolOutput(
            path=out_file,
            suggested_name=f"{stem}-sap-xep.pdf",
            page_count=len(kept_pages),
            byte_size=out_file.stat().st_size,
            detail_label=detail,
        )
    ]


def sign_pdf(
    source_path: Path,
    output_path: Path,
    *,
    signature_png_bytes: bytes,
    page_target: str = "last",
    position: str = "bottom_right",
    scale_pct: int = 24,
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Stamp a transparent electronic signature image cleanly onto chosen PDF page(s)."""
    import pymupdf as fitz
    from PIL import Image, ImageOps

    if not signature_png_bytes or len(signature_png_bytes) < 64:
        raise ConversionError("Vui lòng vẽ chữ ký hoặc tải ảnh chữ ký lên trước khi ký PDF.")
    if len(signature_png_bytes) > 4 * 1024 * 1024:
        raise ConversionError("Ảnh chữ ký vượt quá giới hạn 4 MB.")

    try:
        with Image.open(io.BytesIO(signature_png_bytes)) as raw_sig_img:
            if raw_sig_img.width * raw_sig_img.height > 25_000_000:
                raise ConversionError("Ảnh chữ ký có độ phân giải quá lớn (> 25 MP).")
            oriented = ImageOps.exif_transpose(raw_sig_img)
            img = oriented.convert("RGBA")
            if oriented is not raw_sig_img:
                oriented.close()
        alpha_ch = img.getchannel("A")
        bbox = alpha_ch.getbbox()
        if bbox is None:
            img.close()
            raise ConversionError("Chữ ký đang trống — hãy vẽ nét chữ ký trước khi xuất PDF.")
        cropped = img.crop(bbox)
        img.close()
        if cropped.width > 1200 or cropped.height > 600:
            cropped.thumbnail((1200, 600), Image.Resampling.LANCZOS)
        sig_w, sig_h = cropped.size
        buf = io.BytesIO()
        cropped.save(buf, format="PNG", optimize=True)
        cropped.close()
        clean_png = buf.getvalue()
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError("Ảnh chữ ký không hợp lệ (hỗ trợ PNG/JPG/WebP).") from exc

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc = fitz.open(str(source_path))
    except Exception as exc:
        raise ConversionError("Không mở được tệp PDF để ký tên.") from exc

    try:
        if doc.is_encrypted:
            raise ConversionError(
                "PDF đang bị khóa mật khẩu. Hãy mở khóa trước khi ký tên.",
                IssueCode.PASSWORD_PROTECTED,
            )
        total = len(doc)
        if total < 1:
            raise ConversionError("PDF không có trang hợp lệ.")

        target_raw = (page_target or "last").strip().lower()
        if target_raw == "last":
            target_indices = [total - 1]
        elif target_raw == "first":
            target_indices = [0]
        elif target_raw == "all":
            target_indices = list(range(total))
        else:
            target_indices = _parse_page_ranges(target_raw, total)

        pct = max(12, min(48, int(scale_pct or 24))) / 100.0
        pos_key = (position or "bottom_right").strip().lower()
        aspect = max(0.15, min(6.0, sig_h / max(sig_w, 1)))

        for idx in target_indices:
            page = doc[idx]
            _normalize_page_rotation(page)
            pr = page.rect
            box_w = pr.width * pct
            box_h = min(box_w * aspect, pr.height * 0.25)
            box_w = box_h / aspect if box_h < box_w * aspect else box_w
            margin_x = min(pr.width * 0.2, max(12.0, pr.width * 0.06))
            margin_y = min(pr.height * 0.2, max(14.0, pr.height * 0.06))

            if pos_key == "bottom_left":
                x0 = pr.x0 + margin_x
                y0 = pr.y1 - margin_y - box_h
            elif pos_key == "bottom_center":
                x0 = pr.x0 + (pr.width - box_w) / 2.0
                y0 = pr.y1 - margin_y - box_h
            elif pos_key == "center":
                x0 = pr.x0 + (pr.width - box_w) / 2.0
                y0 = pr.y0 + (pr.height - box_h) / 2.0
            else:
                x0 = pr.x1 - margin_x - box_w
                y0 = pr.y1 - margin_y - box_h

            x0 = max(pr.x0 + 4.0, min(x0, pr.x1 - box_w - 4.0))
            y0 = max(pr.y0 + 4.0, min(y0, pr.y1 - box_h - 4.0))
            rect = fitz.Rect(x0, y0, x0 + box_w, y0 + box_h)
            page.insert_image(rect, stream=clean_png, keep_proportion=True, overlay=True)

        doc.save(str(output_path), garbage=3, deflate=True)
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError("Không thể chèn chữ ký vào tệp PDF này.") from exc
    finally:
        doc.close()

    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}-da-ky.pdf",
        page_count=total,
        byte_size=output_path.stat().st_size,
        detail_label=f"Đã ký điện tử trên {len(target_indices)}/{total} trang",
    )


def _xlsx_col_letter(col_idx: int) -> str:
    out = []
    n = col_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(65 + rem))
    return "".join(reversed(out))


_INVALID_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_VI_THOUSANDS_DOT_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})+$")


def _xml_escape(text: str) -> str:
    clean = _INVALID_XML_CHARS_RE.sub("", text or "")
    return (
        clean.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _write_minimal_xlsx(output_path: Path, sheets: list[tuple[str, list[list[str]]]]) -> None:
    """Write a valid OOXML .xlsx workbook using pure Python stdlib (zero external deps)."""
    import zipfile

    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    wb_sheets = []
    wb_rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
    ]
    sheet_xmls: list[tuple[str, str]] = []
    used_names: set[str] = set()

    for idx, (raw_title, rows) in enumerate(sheets, start=1):
        safe_title = re.sub(r'[:\\/?*\[\]]', " ", raw_title or f"Sheet{idx}").strip().strip("'")[:28].strip() or f"Sheet{idx}"
        cand = safe_title
        suffix = 2
        while cand.casefold() in used_names:
            cand = f"{safe_title[:24]}_{suffix}"
            suffix += 1
        used_names.add(cand.casefold())

        content_types.append(
            f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
        wb_sheets.append(f'<sheet name="{_xml_escape(cand)}" sheetId="{idx}" r:id="rId{idx}"/>')
        wb_rels.append(
            f'<Relationship Id="rId{idx}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{idx}.xml"/>'
        )

        col_widths: dict[int, int] = {}
        row_xml_parts: list[str] = []
        for r_i, row in enumerate(rows, start=1):
            cells_xml: list[str] = []
            style_attr = ' s="1"' if r_i == 1 else ""
            for c_i, val in enumerate(row, start=1):
                txt = (val or "").strip()
                if not txt:
                    continue
                if len(txt) > 32_767:
                    txt = txt[:32_764] + "..."
                max_line = max((len(ln) for ln in txt.splitlines()), default=len(txt))
                col_widths[c_i] = min(48, max(col_widths.get(c_i, 10), max_line + 3))
                ref = f"{_xlsx_col_letter(c_i)}{r_i}"
                num_cand = txt.replace(" ", "")
                is_leading_zero = bool(re.match(r"^-?0\d+$", num_cand))
                is_vi_thousands = bool(_VI_THOUSANDS_DOT_RE.match(num_cand))
                is_num = (
                    bool(re.match(r"^-?\d+(?:\.\d+)?$", num_cand))
                    and not is_leading_zero
                    and not is_vi_thousands
                )
                if is_num and r_i > 1 and len(num_cand) <= 14:
                    cells_xml.append(f'<c r="{ref}"{style_attr}><v>{num_cand}</v></c>')
                else:
                    cells_xml.append(
                        f'<c r="{ref}" t="inlineStr"{style_attr}><is><t xml:space="preserve">{_xml_escape(txt)}</t></is></c>'
                    )
            if cells_xml:
                row_xml_parts.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')

        cols_xml = ""
        if col_widths:
            col_defs = "".join(
                f'<col min="{c}" max="{c}" width="{w}" customWidth="1"/>'
                for c, w in sorted(col_widths.items())
            )
            cols_xml = f"<cols>{col_defs}</cols>"

        ws_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"{cols_xml}<sheetData>{''.join(row_xml_parts)}</sheetData></worksheet>"
        )
        sheet_xmls.append((f"xl/worksheets/sheet{idx}.xml", ws_xml))

    content_types.append("</Types>")
    wb_rels.append("</Relationships>")
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{"".join(wb_sheets)}</sheets></workbook>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF1E3A8A"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFEFF6FF"/></patternFill></fill>'
        '</fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '</cellXfs></styleSheet>'
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "".join(content_types))
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", "".join(wb_rels))
        zf.writestr("xl/styles.xml", styles_xml)
        for path_in_zip, xml_body in sheet_xmls:
            zf.writestr(path_in_zip, xml_body)


def pdf_to_xlsx(
    source_path: Path,
    output_path: Path,
    *,
    suggested_name: str | None = None,
) -> PdfToolOutput:
    """Extract tables (or structured text lines) from a PDF into a clean Excel (.xlsx) workbook."""
    import pymupdf as fitz

    try:
        doc = fitz.open(str(source_path))
    except Exception as exc:
        raise ConversionError("Không mở được tệp PDF để trích xuất sang Excel.") from exc

    sheets: list[tuple[str, list[list[str]]]] = []
    table_total = 0
    total_pages = 0
    try:
        if doc.is_encrypted:
            raise ConversionError(
                "Tệp PDF đang bị khóa mật khẩu. Hãy mở khóa trước khi chuyển sang Excel.",
                IssueCode.PASSWORD_PROTECTED,
            )
        total_pages = len(doc)
        if total_pages < 1:
            raise ConversionError("Tệp PDF không có trang hợp lệ.")

        max_scan = min(total_pages, 80)
        for p_idx in range(max_scan):
            page = doc[p_idx]
            try:
                finder = page.find_tables()
                tables = list(finder.tables) if finder else []
            except Exception:
                tables = []
            for t_i, tbl in enumerate(tables, start=1):
                try:
                    raw_rows = tbl.extract() or []
                except Exception:
                    continue
                clean_rows: list[list[str]] = []
                for row in raw_rows:
                    cells = [" ".join(str(c or "").split()) for c in (row or [])]
                    if any(cells):
                        clean_rows.append(cells)
                if clean_rows:
                    table_total += 1
                    title = f"Trang {p_idx + 1}" if len(tables) == 1 else f"Tr{p_idx + 1}_Bang{t_i}"
                    sheets.append((title, clean_rows))

        if not sheets:
            fallback_rows: list[list[str]] = [["Trang", "Nội dung trích xuất"]]
            for p_idx in range(max_scan):
                txt = (doc[p_idx].get_text("text") or "").strip()
                for line in txt.splitlines():
                    cleaned = line.strip()
                    if not cleaned:
                        continue
                    cols = [c.strip() for c in re.split(r"\t+|\s{3,}", cleaned) if c.strip()]
                    if len(cols) > 1:
                        fallback_rows.append([str(p_idx + 1), *cols])
                    else:
                        fallback_rows.append([str(p_idx + 1), cleaned])
            if len(fallback_rows) <= 1:
                raise ConversionError(
                    "Không tìm thấy bảng hoặc văn bản chữ trong PDF (nếu là PDF scan ảnh, hãy chạy OCR trước)."
                )
            sheets.append(("Du lieu PDF", fallback_rows))
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError("Không thể trích xuất dữ liệu PDF sang Excel (.xlsx).") from exc
    finally:
        doc.close()

    _write_minimal_xlsx(output_path, sheets)
    preview_blocks: list[dict[str, Any]] = []
    for s_idx, (title, rows) in enumerate(sheets[:4], start=1):
        sample_rows = [[c[:180] for c in r[:12]] for r in rows[:40]]
        preview_blocks.append(
            {
                "page": s_idx,
                "sheet_name": f"{title} ({len(rows)} dòng)",
                "type": "table",
                "rows": sample_rows,
            }
        )
    if len(sheets) > 4:
        preview_blocks.append(
            {
                "page": 5,
                "sheet_name": "Thông tin thêm",
                "type": "paragraph",
                "heading": False,
                "text": f"... và {len(sheets) - 4} trang tính khác trong tệp Excel (.xlsx).",
            }
        )

    scanned_note = f"{max_scan}/{total_pages}" if total_pages > max_scan else str(total_pages)
    detail = (
        f"Trích xuất {table_total} bảng từ {scanned_note} trang"
        if table_total > 0
        else f"Trích xuất dữ liệu văn bản từ {scanned_note} trang"
    )
    return PdfToolOutput(
        path=output_path,
        suggested_name=suggested_name or f"{source_path.stem}.xlsx",
        page_count=total_pages,
        byte_size=output_path.stat().st_size,
        detail_label=detail,
        preview_blocks=preview_blocks,
    )
