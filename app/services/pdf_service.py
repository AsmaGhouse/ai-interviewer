"""PDF validation and text extraction using PyMuPDF."""

import re
import uuid
from dataclasses import dataclass
from pathlib import Path

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None  # type: ignore[assignment]

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None  # type: ignore[assignment]

from app.core.config import get_settings
from app.core.logging import logger


class PDFValidationError(Exception):
    """Raised when an uploaded PDF is invalid, encrypted, corrupt, or scanned."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class ExtractedPDFResult:
    """Result of validating and extracting text from a PDF resume."""

    text: str
    char_count: int
    page_count: int
    truncated: bool = False
    truncation_notice: str | None = None


_ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
    "",
}


def validate_pdf_bytes(
    data: bytes,
    filename: str | None,
    content_type: str | None,
) -> None:
    """Validate file extension, MIME type, size, and PDF magic signature."""
    settings = get_settings()

    if not filename or not filename.lower().endswith(".pdf"):
        raise PDFValidationError(
            "INVALID_FILE_TYPE",
            "Only PDF files are accepted. Please upload a .pdf resume.",
        )

    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct not in _ALLOWED_CONTENT_TYPES:
        raise PDFValidationError(
            "INVALID_MIME_TYPE",
            "Unsupported file type. Please upload a valid PDF document.",
        )

    if not data:
        raise PDFValidationError(
            "EMPTY_FILE",
            "The uploaded file is empty. Please upload a non-empty PDF resume.",
        )

    if len(data) > settings.max_upload_bytes:
        raise PDFValidationError(
            "FILE_TOO_LARGE",
            f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_MB} MB.",
            status_code=413,
        )

    if b"%PDF-" not in data[:1024]:
        raise PDFValidationError(
            "INVALID_PDF_SIGNATURE",
            "The file does not appear to be a valid PDF document.",
        )


def _clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace and strip common page artifacts."""
    lines = []
    for line in raw_text.splitlines():
        stripped = line.strip()
        # Skip standalone page number artifacts like "1", "Page 1 of 2"
        if re.fullmatch(r"(page\s*)?\d+(\s*(of|/)\s*\d+)?", stripped, re.IGNORECASE):
            continue
        lines.append(re.sub(r"[ \t]+", " ", stripped))
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_pdf_text(
    data: bytes,
    filename: str | None,
    content_type: str | None = None,
) -> ExtractedPDFResult:
    """Validate PDF bytes, extract text via a temporary private file, and clean up."""
    settings = get_settings()
    validate_pdf_bytes(data, filename, content_type)

    temp_path: Path = settings.upload_path / f"{uuid.uuid4()}.pdf"
    try:
        temp_path.write_bytes(data)
        if fitz is not None:
            try:
                doc = fitz.open(temp_path)
            except Exception as exc:
                logger.warning("Failed to open uploaded PDF: %s", type(exc).__name__)
                raise PDFValidationError(
                    "CORRUPT_PDF",
                    "Could not read this PDF. It may be corrupt or malformed.",
                ) from exc

            try:
                if doc.is_encrypted or doc.needs_pass:
                    raise PDFValidationError(
                        "ENCRYPTED_PDF",
                        "This PDF is password-protected or encrypted. Please upload an unlocked PDF.",
                    )

                if len(doc) == 0:
                    raise PDFValidationError(
                        "EMPTY_PDF",
                        "The PDF contains no pages.",
                    )

                pages_text = [page.get_text("text") or "" for page in doc]
                page_count = len(doc)
            finally:
                doc.close()
        elif PdfReader is not None:
            try:
                reader = PdfReader(str(temp_path))
                if reader.is_encrypted:
                    raise PDFValidationError(
                        "ENCRYPTED_PDF",
                        "This PDF is password-protected or encrypted. Please upload an unlocked PDF.",
                    )
                if len(reader.pages) == 0:
                    raise PDFValidationError(
                        "EMPTY_PDF",
                        "The PDF contains no pages.",
                    )
                pages_text = [page.extract_text() or "" for page in reader.pages]
                page_count = len(reader.pages)
            except PDFValidationError:
                raise
            except Exception as exc:
                logger.warning("Failed to open uploaded PDF with pypdf: %s", type(exc).__name__)
                raise PDFValidationError(
                    "CORRUPT_PDF",
                    "Could not read this PDF. It may be corrupt or malformed.",
                ) from exc
        else:
            raise PDFValidationError(
                "PDF_ENGINE_UNAVAILABLE",
                "No PDF parser is available on the server. Install pymupdf or pypdf.",
                status_code=500,
            )
    finally:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                logger.warning("Could not delete temporary upload file")

    cleaned = _clean_extracted_text("\n\n".join(pages_text))
    non_ws_count = len(re.sub(r"\s+", "", cleaned))
    if non_ws_count < 40:
        raise PDFValidationError(
            "SCANNED_OR_EMPTY_PDF",
            "Not enough readable text could be extracted from this PDF. "
            "OCR for scanned or image-only PDFs is not supported in this MVP. "
            "Please upload a text-readable PDF.",
        )

    truncated = False
    truncation_notice = None
    if len(cleaned) > settings.MAX_RESUME_CHARS:
        cleaned = cleaned[: settings.MAX_RESUME_CHARS].rstrip()
        truncated = True
        truncation_notice = (
            f"Resume text exceeded {settings.MAX_RESUME_CHARS} characters and was "
            "safely truncated for analysis."
        )

    return ExtractedPDFResult(
        text=cleaned,
        char_count=len(cleaned),
        page_count=page_count,
        truncated=truncated,
        truncation_notice=truncation_notice,
    )
