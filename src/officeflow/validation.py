"""Preflight checks for explicitly selected Office files."""

from __future__ import annotations

import zipfile
from pathlib import Path

from PIL import Image, ImageFile
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ImageFile.LOAD_TRUNCATED_IMAGES = True

from .messages_vi import ISSUE_MESSAGES
from .models import ConversionIssue, IssueCode, SourceFile, SourceStatus

_OOXML_EXTENSIONS = {".docx", ".xlsx", ".pptx"}
_ODF_EXTENSIONS = {".odt", ".ods", ".odp"}
_LEGACY_OFFICE_EXTENSIONS = {".doc", ".xls", ".ppt", ".rtf"}
OFFICE_EXTENSIONS = _OOXML_EXTENSIONS | _ODF_EXTENSIONS | _LEGACY_OFFICE_EXTENSIONS
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
OCR_EXTENSIONS = IMAGE_EXTENSIONS | {".pdf"}
SUPPORTED_EXTENSIONS = OFFICE_EXTENSIONS | OCR_EXTENSIONS
REJECTED_EXTENSIONS = {".docm", ".xlsm", ".pptm", ".gif"}
_HEIF_REGISTERED = False


def ensure_heif_support() -> bool:
    """Register pillow-heif opener lazily so iPhone .heic/.heif images open seamlessly."""
    global _HEIF_REGISTERED
    if _HEIF_REGISTERED:
        return True
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        _HEIF_REGISTERED = True
        return True
    except Exception:
        return False
MAX_FILES_PER_BATCH = 20
MAX_SINGLE_FILE_BYTES = 100 * 1024 * 1024
MAX_BATCH_BYTES = 500 * 1024 * 1024
_CFB_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
_ZIP_SIGNATURE = b"PK\x03\x04"
_OOXML_MAIN_PARTS = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}


def _looks_like_text_document(header: bytes) -> bool:
    """Detect RTF, Word 2003 XML, or HTML exports commonly saved with .doc/.xls/.rtf extensions."""
    trimmed = header.lstrip(b"\xef\xbb\xbf\xff\xfe\xfe\xff \t\r\n").lower()
    return trimmed.startswith(
        (
            b"{\\rtf",
            b"<?xml",
            b"<!doctype",
            b"<html",
            b"<head",
            b"<body",
            b"<meta",
            b"<table",
            b"<o:",
            b"<w:",
            b"<html",
            b"mime-version:",
        )
    )


def _issue(code: IssueCode, source_id: str, message: str | None = None) -> ConversionIssue:
    return ConversionIssue(
        issue_code=code,
        severity="error",
        message_vi=message or ISSUE_MESSAGES[code],
        source_id=source_id,
        blocks_commit=True,
    )


def validate_source(source: SourceFile) -> list[ConversionIssue]:
    """Check extension and basic OOXML readability without changing the source."""
    extension = source.extension.casefold()
    if extension not in SUPPORTED_EXTENSIONS:
        return [_issue(IssueCode.UNSUPPORTED_TYPE, source.source_id)]

    path = source.source_location
    if path is None or not path.is_file():
        return [_issue(IssueCode.UNREADABLE, source.source_id)]

    try:
        if path.stat().st_size <= 0:
            return [_issue(IssueCode.UNREADABLE, source.source_id)]
        with path.open("rb") as source_stream:
            header = source_stream.read(512)
        signature = header[:8]
        if extension == ".pdf":
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                return [_issue(IssueCode.PASSWORD_PROTECTED, source.source_id)]
            if not reader.pages:
                return [_issue(IssueCode.UNREADABLE, source.source_id)]
            return []
        if extension in IMAGE_EXTENSIONS:
            if extension in {".heic", ".heif"}:
                ensure_heif_support()
            prev_max_pixels = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = 250_000_000
            try:
                with Image.open(path) as image:
                    image.verify()
            finally:
                Image.MAX_IMAGE_PIXELS = prev_max_pixels
            return []
        if extension == ".rtf":
            if not header.lstrip(b"\xef\xbb\xbf \t\r\n").lower().startswith(b"{\\rtf"):
                return [_issue(IssueCode.UNREADABLE, source.source_id)]
            return []
        if extension in {".doc", ".xls", ".ppt"}:
            if signature == _CFB_SIGNATURE or _looks_like_text_document(header):
                return []
            if header.startswith(_ZIP_SIGNATURE):
                # Some users rename .docx/.xlsx/.pptx to .doc/.xls/.ppt; verify ZIP is readable & unlocked.
                with zipfile.ZipFile(path) as package:
                    if any(item.flag_bits & 0x1 for item in package.infolist()):
                        return [_issue(IssueCode.PASSWORD_PROTECTED, source.source_id)]
                return []
            return [_issue(IssueCode.UNREADABLE, source.source_id)]
        if extension in _ODF_EXTENSIONS:
            with zipfile.ZipFile(path) as package:
                members = package.infolist()
                names = {item.filename.casefold() for item in members}
                if "content.xml" not in names:
                    return [_issue(IssueCode.UNREADABLE, source.source_id)]
                if any(item.flag_bits & 0x1 for item in members):
                    return [_issue(IssueCode.PASSWORD_PROTECTED, source.source_id)]
            return []
        if signature == _CFB_SIGNATURE:
            return [
                _issue(
                    IssueCode.PASSWORD_PROTECTED,
                    source.source_id,
                    "Tệp có dạng vùng chứa Office được mã hóa hoặc không phải OOXML hợp lệ. "
                    "Hãy mở tệp và lưu một bản .docx, .xlsx hoặc .pptx không khóa.",
                )
            ]

        with zipfile.ZipFile(path) as package:
            members = package.infolist()
            names = {item.filename.casefold() for item in members}
            required = {"[content_types].xml", "_rels/.rels", _OOXML_MAIN_PARTS[extension]}
            if not required.issubset(names):
                return [_issue(IssueCode.UNREADABLE, source.source_id)]
            if any(item.flag_bits & 0x1 for item in members):
                return [_issue(IssueCode.PASSWORD_PROTECTED, source.source_id)]
    except (
        OSError,
        zipfile.BadZipFile,
        PdfReadError,
        Image.DecompressionBombError,
        RuntimeError,
        ValueError,
        TypeError,
    ):
        return [_issue(IssueCode.UNREADABLE, source.source_id)]

    return []


def apply_preflight(source: SourceFile) -> SourceFile:
    """Attach preflight issues and set the source's initial status."""
    source.issues = validate_source(source)
    if not source.issues:
        source.status = SourceStatus.VALID
    elif source.issues[0].issue_code is IssueCode.UNSUPPORTED_TYPE:
        source.status = SourceStatus.SKIPPED
    else:
        source.status = SourceStatus.FAILED
    return source
