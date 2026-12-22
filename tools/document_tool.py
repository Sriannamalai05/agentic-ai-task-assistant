"""Read uploaded PDF, Word, and text documents for agent analysis."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from tools.pdf_tool import read_pdf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCUMENT_DIR = (PROJECT_ROOT / "data" / "documents").resolve()
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
SUPPORTED_DOCUMENT_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")
DEFAULT_MAX_CHARS = 30_000
MAX_ALLOWED_CHARS = 100_000
WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


class DocumentReadResult(TypedDict):
    """Extracted text and useful metadata returned by read_document."""

    source: str
    file_type: str
    char_count: int
    text: str
    warnings: list[str]
    page_count: int | None


def _extract_docx_text(path: Path) -> str:
    """Extract paragraph text from the main Word document XML, including tables."""

    text_tag = f"{{{WORD_NAMESPACE}}}t"
    break_tag = f"{{{WORD_NAMESPACE}}}br"
    tab_tag = f"{{{WORD_NAMESPACE}}}tab"
    try:
        with ZipFile(path) as archive:
            document_info = archive.getinfo("word/document.xml")
            if document_info.file_size > 4 * MAX_DOCUMENT_BYTES:
                raise ValueError("The Word document expands beyond the supported size.")
            document_xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(document_xml)
    except (BadZipFile, KeyError, ElementTree.ParseError) as exc:
        raise ValueError(
            f"Could not read Word document '{path.name}'. It may be damaged."
        ) from exc

    paragraphs: list[str] = []
    for paragraph in root.iter(f"{{{WORD_NAMESPACE}}}p"):
        parts: list[str] = []
        for element in paragraph.iter():
            if element.tag == text_tag:
                parts.append(element.text or "")
            elif element.tag == break_tag:
                parts.append("\n")
            elif element.tag == tab_tag:
                parts.append("\t")
        paragraph_text = "".join(parts).strip()
        if paragraph_text:
            paragraphs.append(paragraph_text)
    return "\n".join(paragraphs)


def read_document(
    file_path: str | Path,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> DocumentReadResult:
    """Extract readable text from an uploaded PDF, DOCX, TXT, or Markdown file.

    Args:
        file_path: Path to a document uploaded through the app under data/documents/.
        max_chars: Maximum number of extracted characters returned to the agent.

    Raises:
        FileNotFoundError: The uploaded document does not exist.
        ValueError: The path, file type, size, or character limit is invalid.
    """

    if not isinstance(file_path, (str, Path)) or not str(file_path).strip():
        raise ValueError("file_path must be a non-empty document path.")
    if (
        not isinstance(max_chars, int)
        or isinstance(max_chars, bool)
        or not 1 <= max_chars <= MAX_ALLOWED_CHARS
    ):
        raise ValueError(f"max_chars must be from 1 to {MAX_ALLOWED_CHARS}.")

    supplied_path = Path(file_path).expanduser()
    candidate = (
        supplied_path
        if supplied_path.is_absolute()
        else PROJECT_ROOT / supplied_path
    )
    path = candidate.resolve()
    if not path.is_relative_to(DOCUMENT_DIR):
        raise ValueError("Document analysis is limited to uploaded files under data/documents/.")
    if not path.is_file():
        raise FileNotFoundError(f"Uploaded document not found: {path.name}")

    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise ValueError("Supported document formats are PDF, DOCX, TXT, and MD.")
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError("Documents must be 20 MB or smaller.")

    page_count: int | None = None
    warnings: list[str] = []
    if suffix == ".pdf":
        pdf_result = read_pdf(path)
        full_text = pdf_result["text"]
        page_count = pdf_result["page_count"]
        warnings.extend(pdf_result["warnings"])
    elif suffix == ".docx":
        full_text = _extract_docx_text(path)
    else:
        raw_text = path.read_bytes()
        try:
            full_text = raw_text.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                full_text = raw_text.decode("cp1252")
            except UnicodeDecodeError as exc:
                raise ValueError(
                    f"Could not decode text document '{path.name}'."
                ) from exc

    if not full_text.strip():
        warnings.append("No readable text was extracted from this document.")

    char_count = len(full_text)
    if char_count > max_chars:
        full_text = full_text[:max_chars]
        warnings.append(
            f"Text was shortened to {max_chars:,} characters to fit the analysis context."
        )

    return {
        "source": path.name,
        "file_type": suffix.lstrip("."),
        "char_count": char_count,
        "text": full_text,
        "warnings": warnings,
        "page_count": page_count,
    }
