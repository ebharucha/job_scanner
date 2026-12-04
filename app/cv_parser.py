"""Real text extraction for uploaded PDF and DOCX curricula vitae."""

from __future__ import annotations

import io
import re
from pathlib import Path

from docx import Document
from pypdf import PdfReader

MAX_CV_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx"}


class CVParseError(ValueError):
    """Raised when an upload cannot be parsed."""


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # pypdf raises several unrelated exception types
        raise CVParseError(f"Could not read PDF: {exc}") from exc
    text = clean_text("\n".join(pages))
    if not text:
        raise CVParseError(
            "No selectable text found in this PDF. If it is a scan, export it as text-based PDF or DOCX."
        )
    return text


def parse_docx(data: bytes) -> str:
    try:
        document = Document(io.BytesIO(data))
        parts = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.extend(cell.text for cell in row.cells)
    except Exception as exc:
        raise CVParseError(f"Could not read DOCX: {exc}") from exc
    text = clean_text("\n".join(parts))
    if not text:
        raise CVParseError("The DOCX file did not contain any readable text.")
    return text


def parse_cv(filename: str, data: bytes) -> str:
    if not data:
        raise CVParseError("The uploaded file is empty.")
    if len(data) > MAX_CV_BYTES:
        raise CVParseError("The uploaded CV must be 10 MB or smaller.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise CVParseError("Only PDF and DOCX files are supported.")
    return parse_pdf(data) if suffix == ".pdf" else parse_docx(data)
