"""Read text and basic source information from PDF files with pypdf."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PDFPage(TypedDict):
    """Text extracted from one PDF page."""

    page_number: int
    text: str


class PDFReadResult(TypedDict):
    """Extracted PDF content and basic metadata returned by read_pdf."""

    source: str
    page_count: int
    pages_read: int
    pages: list[PDFPage]
    text: str
    warnings: list[str]


class _PDFReadProblem(ValueError):
    """Expected PDF input problem with a message safe to show to the user."""


def read_pdf(
    file_path: str | Path,
    max_pages: int | None = None,
) -> PDFReadResult:
    """Extract page text and source metadata from a PDF.

    Args:
        file_path: Path to an existing PDF file.
        max_pages: Optional positive limit for the number of pages to read.

    Raises:
        FileNotFoundError: The path does not exist.
        ValueError: The file is not a PDF, is unreadable/encrypted, or the
            page limit is invalid.
        PermissionError: The process cannot read the file.

    Scanned image-only pages may return empty text because OCR is not included.
    """

    if not isinstance(file_path, (str, Path)) or not str(file_path).strip():
        raise ValueError("file_path must be a non-empty path to a PDF file.")
    if max_pages is not None and (
        not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1
    ):
        raise ValueError("max_pages must be a positive integer or None.")

    path = Path(file_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {path}")
    if not path.is_file():
        raise ValueError(f"PDF path is not a file: {path}")
    if path.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a .pdf file, received: {path.name}")

    try:
        if path.stat().st_size == 0:
            raise _PDFReadProblem(f"PDF file is empty: {path.name}")
        with path.open("rb") as pdf_stream:
            reader = PdfReader(pdf_stream, strict=False)
            if reader.is_encrypted:
                raise _PDFReadProblem(
                    f"PDF is password-protected and cannot be read: {path.name}"
                )

            page_count = len(reader.pages)
            if page_count == 0:
                raise _PDFReadProblem(f"PDF contains no pages: {path.name}")

            pages_to_read = page_count if max_pages is None else min(page_count, max_pages)
            pages: list[PDFPage] = []
            warnings: list[str] = []
            for index in range(pages_to_read):
                try:
                    page_text = reader.pages[index].extract_text() or ""
                    page_text = page_text.strip()
                except Exception as exc:
                    page_text = ""
                    warnings.append(
                        f"Could not extract page {index + 1} "
                        f"({type(exc).__name__})."
                    )
                pages.append({"page_number": index + 1, "text": page_text})
    except _PDFReadProblem:
        raise
    except PdfReadError as exc:
        raise ValueError(
            f"Could not read PDF '{path.name}'. It may be damaged or malformed."
        ) from exc
    except PermissionError as exc:
        raise PermissionError(f"Cannot read PDF file: {path}") from exc
    except OSError as exc:
        raise OSError(f"Could not open PDF file: {path}") from exc
    except Exception as exc:
        raise ValueError(
            f"Unexpected error while reading PDF '{path.name}' "
            f"({type(exc).__name__})."
        ) from exc

    full_text = "\n\n".join(page["text"] for page in pages)
    if not full_text.strip():
        warnings.append(
            "No selectable text was found. This may be a scanned PDF; OCR is not included."
        )

    return {
        "source": path.name,
        "page_count": page_count,
        "pages_read": len(pages),
        "pages": pages,
        "text": full_text,
        "warnings": warnings,
    }
