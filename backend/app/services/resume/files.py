"""Upload validation and text extraction for untrusted resume files.

Defence in depth:
- File type is decided by magic bytes plus container structure, never by filename or client MIME type.
- DOCX (a zip) is checked for entry count, total uncompressed size and compression ratio (zip-bomb
  guard); macro-enabled documents are rejected.
- PDFs: encrypted files are rejected, pages are capped, and nothing embedded is ever executed.
- Scanned PDFs (no text layer) are detected. OCR runs only when enabled and the `tesseract` binary
  exists; otherwise the user gets a clear, actionable error.
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Literal

from app.config import get_settings

FileKind = Literal["pdf", "docx"]

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_MAX_ZIP_ENTRIES = 2000
_MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024
_MAX_ZIP_RATIO = 100
_MIN_CHARS_PER_PAGE = 80  # below this on average, treat the PDF as scanned


class ResumeFileError(Exception):
    """A user-facing problem with the uploaded file. `code` is stable for the frontend."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ExtractedDocument:
    kind: FileKind
    text: str
    page_count: int
    method: Literal["text_layer", "docx", "ocr"]
    warnings: list[str] = field(default_factory=list)


def detect_kind(data: bytes) -> FileKind:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile as exc:
            raise ResumeFileError("corrupt_file", "This file looks damaged and couldn't be opened.") from exc
        if "word/vbaProject.bin" in names:
            raise ResumeFileError("macro_document", "Documents with macros aren't accepted. Save it as a plain .docx.")
        if "word/document.xml" in names and "[Content_Types].xml" in names:
            return "docx"
    raise ResumeFileError("unsupported_type", "Upload a PDF or Word (.docx) file. Other formats aren't supported.")


def mime_for(kind: FileKind) -> str:
    return PDF_MIME if kind == "pdf" else DOCX_MIME


def validate_upload(data: bytes) -> FileKind:
    s = get_settings()
    if not data:
        raise ResumeFileError("empty_file", "The file is empty.")
    if len(data) > s.MAX_UPLOAD_MB * 1024 * 1024:
        raise ResumeFileError("file_too_large", f"Files must be {s.MAX_UPLOAD_MB} MB or smaller.")
    kind = detect_kind(data)
    if kind == "docx":
        _check_zip_safety(data)
    return kind


def _check_zip_safety(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise ResumeFileError("unsafe_archive", "This document has an unusual structure and was rejected.")
        total = sum(i.file_size for i in infos)
        packed = max(1, sum(i.compress_size for i in infos))
        if total > _MAX_ZIP_UNCOMPRESSED or total / packed > _MAX_ZIP_RATIO:
            raise ResumeFileError("unsafe_archive", "This document expands to an unsafe size and was rejected.")


def clean_text(text: str) -> str:
    """Normalize unicode, bullets and whitespace while keeping line structure."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace(" ", " ").replace("​", "")
    text = re.sub(r"[•●▪◦‣⁃■►➢∙]", "•", text)
    text = re.sub(r"(?m)^[ \t]*[-*–]\s+", "• ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"(?m)[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Rejoin words hyphenated across PDF line breaks: "develop-\nment" -> "development"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    return text.strip()


def _extract_pdf(data: bytes) -> ExtractedDocument:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    s = get_settings()
    try:
        reader = PdfReader(io.BytesIO(data))
    except (PdfReadError, ValueError, OSError) as exc:
        raise ResumeFileError("corrupt_file", "This PDF couldn't be read. Try exporting it again.") from exc
    if reader.is_encrypted:
        raise ResumeFileError("encrypted_pdf", "This PDF is password-protected. Upload a version without a password.")
    pages = len(reader.pages)
    if pages > s.MAX_RESUME_PAGES:
        raise ResumeFileError(
            "too_many_pages", f"This PDF has {pages} pages. Resumes are limited to {s.MAX_RESUME_PAGES}."
        )
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:  # noqa: BLE001 — one bad page shouldn't sink the document
            parts.append("")
    text = clean_text(_collapse_layout_spacing("\n".join(parts)))
    doc = ExtractedDocument("pdf", text, pages, "text_layer")
    if len(re.sub(r"\s", "", text)) < _MIN_CHARS_PER_PAGE * max(1, pages):
        return _ocr_or_fail(data, pages, doc)
    return doc


def _collapse_layout_spacing(text: str) -> str:
    # Layout mode pads columns with long runs of spaces; keep a visible separator for columns.
    return re.sub(r" {4,}", "   ", text)


def ocr_available() -> bool:
    return get_settings().OCR_ENABLED and shutil.which("tesseract") is not None


def _ocr_or_fail(data: bytes, pages: int, partial: ExtractedDocument) -> ExtractedDocument:
    if not ocr_available():
        raise ResumeFileError(
            "scanned_pdf",
            "This PDF looks scanned (it has no selectable text), and text recognition isn't available on this "
            "server. Export your resume from Word or Google Docs as a PDF, or upload the .docx.",
        )
    import pypdfium2 as pdfium

    texts: list[str] = []
    pdf = pdfium.PdfDocument(data)
    try:
        for i in range(len(pdf)):
            img = pdf[i].render(scale=300 / 72).to_pil()
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            try:
                out = subprocess.run(  # noqa: S603 — fixed binary, no shell, data via stdin
                    ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "4"],  # noqa: S607
                    input=buf.getvalue(),
                    capture_output=True,
                    timeout=60,
                    check=True,
                )
            except (subprocess.SubprocessError, OSError) as exc:
                raise ResumeFileError("ocr_failed", "Text recognition failed on this scanned PDF.") from exc
            texts.append(out.stdout.decode("utf-8", "replace"))
    finally:
        pdf.close()
    text = clean_text("\n".join(texts))
    if len(re.sub(r"\s", "", text)) < 200:
        raise ResumeFileError("unreadable", "We couldn't read enough text from this file to analyse it.")
    return ExtractedDocument(
        "pdf",
        text,
        pages,
        "ocr",
        warnings=[
            *partial.warnings,
            "This PDF had no text layer, so its text was recognised from images (OCR). Check the extracted "
            "details carefully; OCR can misread characters. Many applicant tracking systems can't read scanned "
            "resumes, so a text-based PDF is safer to send.",
        ],
    )


def _extract_docx(data: bytes) -> ExtractedDocument:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 — python-docx raises a variety of errors for bad files
        raise ResumeFileError("corrupt_file", "This Word document couldn't be read.") from exc

    lines: list[str] = []
    warnings: list[str] = []
    used_tables = False

    def para_text(p: Paragraph) -> str:
        t = p.text.strip()
        if not t:
            return ""
        style = (p.style.name or "").lower() if p.style is not None else ""
        is_list = "list" in style or p._p.pPr is not None and p._p.pPr.numPr is not None
        return f"• {t}" if is_list and not t.startswith("•") else t

    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            t = para_text(Paragraph(child, document))
            if t:
                lines.append(t)
        elif tag == "tbl":
            used_tables = True
            table = Table(child, document)
            for row in table.rows:
                cells: list[str] = []
                for c in row.cells:
                    ct = "\n".join(filter(None, (para_text(p) for p in c.paragraphs)))
                    if ct and ct not in cells:
                        cells.append(ct)
                if cells:
                    lines.append("   ".join(cells))
    # Header/footer often hold contact details.
    for section in document.sections:
        for p in section.header.paragraphs:
            if p.text.strip():
                lines.insert(0, p.text.strip())
    if used_tables:
        warnings.append(
            "Your document uses tables for layout. Some applicant tracking systems read tables out of order."
        )
    text = clean_text("\n".join(lines))
    if len(text) < 100:
        raise ResumeFileError("unreadable", "This document has too little text to analyse.")
    approx_pages = max(1, round(len(text.split()) / 500))
    return ExtractedDocument("docx", text, approx_pages, "docx", warnings)


def extract_text(data: bytes, kind: FileKind) -> ExtractedDocument:
    return _extract_pdf(data) if kind == "pdf" else _extract_docx(data)
