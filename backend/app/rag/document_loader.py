"""Secure streaming file validation and layout-aware extraction for PDF, DOCX, and TXT."""

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument
from fastapi import UploadFile, status

from app.core.errors import AppError
from app.models.enums import DocumentType
from app.rag.text_processor import normalize_text

STREAM_CHUNK_BYTES = 64 * 1024  # 64 KB streaming chunks
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # Guard against ZIP bombs
MAX_PDF_PAGES = 300
_EXTENSION_MAP: dict[str, DocumentType] = {
    ".pdf": DocumentType.PDF,
    ".docx": DocumentType.DOCX,
    ".txt": DocumentType.TXT,
}
_TXT_HEADING_RE = re.compile(r"^(?:#{1,3}\s+(.+)|(\d+\.\s+[A-Z][^\n]{2,80}))$")


@dataclass(frozen=True, slots=True)
class ExtractedSection:
    """A text block extracted from a document along with its source location."""

    text: str
    page_or_section: str


def _validate_docx_bytes(data: bytes) -> None:
    """Verify DOCX ZIP magic bytes, required OOXML entry, and decompression cap."""
    if not data.startswith(b"PK\x03\x04"):
        raise AppError(
            "File signature does not match a valid DOCX archive.",
            code="invalid_file_format",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise AppError(
                    "Uploaded archive is not a valid DOCX document.",
                    code="invalid_file_format",
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                )
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise AppError(
                    "DOCX archive exceeds safe uncompressed size limits.",
                    code="unsafe_file",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
    except zipfile.BadZipFile as exc:
        raise AppError(
            "Corrupted DOCX file.",
            code="corrupted_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc


def validate_file_bytes(
    *,
    filename: str | None,
    data: bytes,
) -> DocumentType:
    """Validate extension and binary signature/content without trusting client MIME types."""
    if not data:
        raise AppError(
            "Uploaded document is empty.",
            code="empty_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    ext = Path(filename or "").suffix.lower()
    doc_type = _EXTENSION_MAP.get(ext)
    if doc_type is None:
        raise AppError(
            "Unsupported file type. Only PDF, DOCX, and TXT files are permitted.",
            code="unsupported_file_type",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    if doc_type == DocumentType.PDF:
        if not data.startswith(b"%PDF-"):
            raise AppError(
                "File content does not match a valid PDF signature.",
                code="invalid_file_format",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
    elif doc_type == DocumentType.DOCX:
        _validate_docx_bytes(data)
    elif doc_type == DocumentType.TXT:
        if b"\x00" in data:
            raise AppError(
                "Binary content detected in TXT upload.",
                code="invalid_file_format",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(
                "TXT files must be valid UTF-8 encoded text.",
                code="invalid_file_format",
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            ) from exc

    return doc_type


async def read_validated_upload(
    file: UploadFile,
    *,
    max_bytes: int,
) -> tuple[bytes, DocumentType]:
    """Stream upload in 64 KB chunks, enforcing max_bytes before full buffering."""
    chunks: list[bytes] = []
    total = 0

    while chunk := await file.read(STREAM_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                f"File exceeds the maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                code="file_too_large",
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    doc_type = validate_file_bytes(filename=file.filename, data=data)
    return data, doc_type


def _extract_pdf(data: bytes) -> list[ExtractedSection]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise AppError(
            "Unable to parse PDF file; the document may be corrupted or encrypted.",
            code="corrupted_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    sections: list[ExtractedSection] = []
    try:
        if doc.is_encrypted:
            raise AppError(
                "Password-protected PDF files are not supported.",
                code="corrupted_document",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if doc.page_count > MAX_PDF_PAGES:
            raise AppError(
                f"PDF exceeds maximum supported page count ({MAX_PDF_PAGES} pages).",
                code="file_too_large",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            raw = page.get_text("text")
            cleaned = normalize_text(raw if isinstance(raw, str) else "")
            if cleaned:
                sections.append(ExtractedSection(text=cleaned, page_or_section=f"Page {idx + 1}"))
    finally:
        doc.close()

    if not sections:
        raise AppError(
            "No extractable text found in PDF (it may be empty or a scanned image-only file).",
            code="empty_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return sections


def _extract_docx(data: bytes) -> list[ExtractedSection]:
    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception as exc:
        raise AppError(
            "Unable to parse DOCX file; the document may be corrupted.",
            code="corrupted_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    sections: list[ExtractedSection] = []
    current_heading = "Overview"
    buffer: list[str] = []

    def _flush() -> None:
        nonlocal buffer
        merged = normalize_text("\n\n".join(buffer))
        if merged:
            sections.append(ExtractedSection(text=merged, page_or_section=current_heading))
        buffer = []

    for para in doc.paragraphs:
        text = normalize_text(para.text)
        if not text:
            continue
        style_name = (para.style.name if para.style else "") or ""
        if style_name.lower().startswith("heading"):
            _flush()
            current_heading = text[:120]
        else:
            buffer.append(text)

    _flush()

    for table_idx, table in enumerate(doc.tables, start=1):
        rows_md: list[str] = []
        for row_idx, row in enumerate(table.rows):
            cells = [normalize_text(cell.text).replace("\n", " ") for cell in row.cells]
            if not any(cells):
                continue
            rows_md.append("| " + " | ".join(cells) + " |")
            if row_idx == 0:
                rows_md.append("| " + " | ".join("---" for _ in cells) + " |")
        if rows_md:
            sections.append(
                ExtractedSection(
                    text="\n".join(rows_md),
                    page_or_section=f"Table {table_idx}",
                )
            )

    if not sections:
        raise AppError(
            "No extractable text found in DOCX document.",
            code="empty_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return sections


def _extract_txt(data: bytes) -> list[ExtractedSection]:
    decoded = normalize_text(data.decode("utf-8-sig"))
    if not decoded:
        raise AppError(
            "Uploaded TXT document contains no readable text.",
            code="empty_document",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sections: list[ExtractedSection] = []
    current_heading = "Document"
    buffer: list[str] = []

    def _flush() -> None:
        nonlocal buffer
        merged = normalize_text("\n".join(buffer))
        if merged:
            sections.append(ExtractedSection(text=merged, page_or_section=current_heading))
        buffer = []

    for line in decoded.split("\n"):
        match = _TXT_HEADING_RE.match(line.strip())
        if match:
            _flush()
            heading = (match.group(1) or match.group(2) or "Section").strip()
            current_heading = heading[:120]
        else:
            buffer.append(line)

    _flush()
    if not sections:
        sections.append(ExtractedSection(text=decoded, page_or_section="Document"))
    return sections


def extract_sections(data: bytes, file_type: DocumentType) -> list[ExtractedSection]:
    """Extract normalized sections with provenance metadata for PDF, DOCX, or TXT."""
    if file_type == DocumentType.PDF:
        return _extract_pdf(data)
    if file_type == DocumentType.DOCX:
        return _extract_docx(data)
    if file_type == DocumentType.TXT:
        return _extract_txt(data)
    raise AppError(
        "Unsupported file type.",
        code="unsupported_file_type",
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    )
