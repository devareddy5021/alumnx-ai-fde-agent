"""Ephemeral in-memory PDF / DOCX resume parser with PII contact-detail redaction.

Security guarantees:
- Validates extension (.pdf, .docx), MIME type, and max file size (default 5 MB).
- Never writes uploaded resume files to disk or object storage.
- Redacts emails, phone numbers, and personal/social URLs BEFORE sending text to MCP.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Tuple

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/octet-stream",  # Some browsers send generic type for .docx
}


class ResumeValidationError(Exception):
    """Raised when an uploaded resume violates type, size, or readability checks."""


@dataclass
class ParsedResume:
    filename: str
    raw_text: str
    redacted_text: str
    redaction_counts: dict


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}|\d{5}[\s.-]\d{5}|\d{10,12})(?!\d)"
)
SOCIAL_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com|twitter\.com|x\.com|medium\.com|behance\.net|dribbble\.com)/\S+",
    re.IGNORECASE,
)
GENERIC_URL_RE = re.compile(r"\bwww\.[A-Za-z0-9.-]+\.[A-Za-z]{2,}\S*", re.IGNORECASE)
ADDRESS_HINT_RE = re.compile(
    r"^(?:address|residence|dob|date of birth|gender|marital status)\s*[:\-].*$",
    re.IGNORECASE | re.MULTILINE,
)


def redact_contact_details(text: str) -> Tuple[str, dict]:
    """Strip personal contact details before sending resume text to external MCP tools."""
    counts = {"emails": 0, "phones": 0, "urls": 0, "personal_lines": 0}

    def _sub_email(_m):
        counts["emails"] += 1
        return "[REDACTED_EMAIL]"

    def _sub_phone(_m):
        counts["phones"] += 1
        return "[REDACTED_PHONE]"

    def _sub_url(_m):
        counts["urls"] += 1
        return "[REDACTED_URL]"

    def _sub_addr(_m):
        counts["personal_lines"] += 1
        return "[REDACTED_PERSONAL_INFO]"

    cleaned = EMAIL_RE.sub(_sub_email, text)
    cleaned = SOCIAL_URL_RE.sub(_sub_url, cleaned)
    cleaned = GENERIC_URL_RE.sub(_sub_url, cleaned)
    cleaned = PHONE_RE.sub(_sub_phone, cleaned)
    cleaned = ADDRESS_HINT_RE.sub(_sub_addr, cleaned)
    return cleaned.strip(), counts


def _extract_pdf_text(data: bytes) -> str:
    # Primary: pypdf (pure Python, in-memory)
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(pages).strip()
        if text:
            return text
    except ImportError:
        pass
    except Exception as exc:
        raise ResumeValidationError(f"Could not read PDF file: {exc}") from exc

    # Fallback: system pdftotext reading stdin & writing stdout (no file saved!)
    try:
        proc = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", "-", "-"],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            text = proc.stdout.decode("utf-8", errors="ignore").strip()
            if text:
                return text
    except (FileNotFoundError, subprocess.SubprocessError):
        pass

    raise ResumeValidationError(
        "Unable to extract text from PDF. Please upload a text-based PDF (not a scanned image) or a .docx file."
    )


def _extract_docx_text(data: bytes) -> str:
    # Primary: python-docx (pure Python, in-memory)
    try:
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    parts.append(row_text)
        text = "\n".join(parts).strip()
        if text:
            return text
    except Exception:
        # Fall back to direct OOXML extraction for minimal/non-standard .docx archives
        pass

    # Zero-dependency fallback: parse word/document.xml directly in memory via stdlib zipfile
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ResumeValidationError("Invalid .docx archive: missing document body.")
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for p in root.findall(".//w:p", ns):
            texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
            if texts:
                paragraphs.append("".join(texts))
        text = "\n".join(paragraphs).strip()
        if text:
            return text
    except zipfile.BadZipFile as exc:
        raise ResumeValidationError("Invalid or corrupted .docx file.") from exc
    except ET.ParseError as exc:
        raise ResumeValidationError("Corrupted Word XML content.") from exc

    raise ResumeValidationError("No readable text found inside the uploaded .docx file.")


def parse_resume_bytes(filename: str, data: bytes, content_type: str = "") -> ParsedResume:
    """Validate and parse an uploaded PDF or DOCX resume strictly in memory."""
    settings = get_settings()
    if not filename:
        raise ResumeValidationError("Missing filename.")
    _, ext = os.path.splitext(filename.lower())
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeValidationError("Unsupported file type. Please upload a PDF (.pdf) or Word (.docx) resume.")
    if content_type and content_type.lower().split(";")[0].strip() not in ALLOWED_MIME_TYPES:
        raise ResumeValidationError(f"Unsupported MIME type: {content_type}")
    if not data:
        raise ResumeValidationError("Uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise ResumeValidationError(f"File exceeds the {settings.max_upload_mb} MB limit.")

    if ext == ".pdf":
        raw_text = _extract_pdf_text(data)
    else:
        raw_text = _extract_docx_text(data)

    if len(raw_text.strip()) < 40:
        raise ResumeValidationError(
            "Too little readable text was found. Please upload a text-based PDF or .docx resume."
        )

    redacted, counts = redact_contact_details(raw_text)
    return ParsedResume(
        filename=os.path.basename(filename),
        raw_text=raw_text,
        redacted_text=redacted,
        redaction_counts=counts,
    )
