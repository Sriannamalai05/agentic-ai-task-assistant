"""Sparse retrieval helpers for grounding answers in local documents."""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import TypedDict

from tools.document_tool import (
    MAX_ALLOWED_CHARS,
    MAX_DOCUMENT_BYTES,
    PROJECT_ROOT,
    read_document,
)
from tools.pdf_tool import read_pdf

DATA_DIR = (PROJECT_ROOT / "data").resolve()
CHUNK_CHARS = 1_200
CHUNK_OVERLAP = 180
DEFAULT_TOP_K = 5
MAX_TOP_K = 8
BM25_K1 = 1.5
BM25_B = 0.75
TOKEN_PATTERN = re.compile(r"[\w'-]+", re.UNICODE)


class Passage(TypedDict):
    """A retrieved document passage and the source location to cite."""

    citation: str
    score: float
    text: str


class RetrievalResult(TypedDict):
    """Retrieved context ready to be supplied to a language model."""

    source: str
    retrieval_method: str
    matched: bool
    overview: bool
    passages: list[Passage]
    warnings: list[str]


def _resolve_data_path(file_path: str | Path) -> Path:
    """Resolve a requested document while keeping reads inside this app's data folder."""

    if not isinstance(file_path, (str, Path)) or not str(file_path).strip():
        raise ValueError("file_path must be a non-empty path under data/.")

    supplied_path = Path(file_path).expanduser()
    candidate = supplied_path if supplied_path.is_absolute() else PROJECT_ROOT / supplied_path
    path = candidate.resolve()
    if not path.is_relative_to(DATA_DIR):
        raise ValueError("Document retrieval is limited to files under data/.")
    if not path.is_file():
        raise FileNotFoundError(f"Document not found: {path.name}")
    if path.suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
        raise ValueError("Supported documents are PDF, DOCX, TXT, and Markdown files.")
    if path.stat().st_size > MAX_DOCUMENT_BYTES:
        raise ValueError("Documents must be 20 MB or smaller.")
    return path


def _split_text(text: str) -> list[str]:
    """Create overlapping character chunks without depending on an embedding model."""

    normalized = " ".join(text.split())
    if not normalized:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + CHUNK_CHARS, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start + (CHUNK_CHARS * 3 // 4), end)
            if boundary > start:
                end = boundary

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(start + 1, end - CHUNK_OVERLAP)

    return chunks


def _document_chunks(path: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Extract a supported document and retain page locations when available."""

    warnings: list[str] = []
    chunks: list[tuple[str, str]] = []
    if path.suffix.lower() == ".pdf":
        pdf_result = read_pdf(path)
        warnings.extend(pdf_result["warnings"])
        remaining_chars = MAX_ALLOWED_CHARS
        chunk_number = 0
        for page in pdf_result["pages"]:
            page_text = page["text"]
            if not page_text or remaining_chars <= 0:
                continue
            excerpt = page_text[:remaining_chars]
            remaining_chars -= len(excerpt)
            for chunk in _split_text(excerpt):
                chunk_number += 1
                location = f"page {page['page_number']}, chunk {chunk_number}"
                chunks.append((location, chunk))
        if sum(len(page["text"]) for page in pdf_result["pages"]) > MAX_ALLOWED_CHARS:
            warnings.append(
                f"Text was shortened to {MAX_ALLOWED_CHARS:,} characters for retrieval."
            )
    else:
        document = read_document(path, max_chars=MAX_ALLOWED_CHARS)
        warnings.extend(document["warnings"])
        chunks.extend(
            (f"chunk {index}", chunk)
            for index, chunk in enumerate(_split_text(document["text"]), start=1)
        )

    return chunks, warnings


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in TOKEN_PATTERN.findall(text)]


def _bm25_scores(query: str, documents: list[str]) -> list[float]:
    """Score chunks with BM25, a lightweight sparse keyword retrieval method."""

    query_terms = _tokens(query)
    tokenized_documents = [_tokens(document) for document in documents]
    if not query_terms or not tokenized_documents:
        return [0.0] * len(documents)

    document_frequency: Counter[str] = Counter()
    for tokens in tokenized_documents:
        document_frequency.update(set(tokens))

    document_count = len(tokenized_documents)
    average_length = sum(map(len, tokenized_documents)) / document_count
    if average_length <= 0:
        return [0.0] * document_count

    scores: list[float] = []
    for tokens in tokenized_documents:
        frequencies = Counter(tokens)
        document_length = len(tokens)
        score = 0.0
        for term, query_frequency in Counter(query_terms).items():
            term_frequency = frequencies.get(term, 0)
            if not term_frequency:
                continue
            inverse_document_frequency = math.log(
                1
                + (document_count - document_frequency[term] + 0.5)
                / (document_frequency[term] + 0.5)
            )
            denominator = term_frequency + BM25_K1 * (
                1 - BM25_B + BM25_B * document_length / average_length
            )
            score += (
                inverse_document_frequency
                * term_frequency
                * (BM25_K1 + 1)
                / denominator
                * query_frequency
            )
        scores.append(score)

    return scores


def _overview_indexes(count: int, top_k: int) -> list[int]:
    """Select passages distributed across a document for broad summary requests."""

    if count <= top_k:
        return list(range(count))
    if top_k == 1:
        return [0]
    indexes = [round(position * (count - 1) / (top_k - 1)) for position in range(top_k)]
    return list(dict.fromkeys(indexes))


def retrieve_document(
    file_path: str | Path,
    question: str,
    top_k: int = DEFAULT_TOP_K,
    overview: bool = False,
) -> RetrievalResult:
    """Retrieve relevant document chunks for grounded question answering.

    The retrieval stage uses BM25 sparse keyword ranking, then returns only the
    selected passages for the agent's language model to use as answer context.
    Set ``overview`` for a summary request to sample passages across the file.
    """

    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must contain the user's document question.")
    if len(question) > 2_000:
        raise ValueError("question must be 2,000 characters or fewer.")
    if not isinstance(top_k, int) or isinstance(top_k, bool) or not 1 <= top_k <= MAX_TOP_K:
        raise ValueError(f"top_k must be from 1 to {MAX_TOP_K}.")
    if not isinstance(overview, bool):
        raise ValueError("overview must be true or false.")

    path = _resolve_data_path(file_path)
    chunks, warnings = _document_chunks(path)
    if not chunks:
        return {
            "source": path.name,
            "retrieval_method": "BM25 sparse keyword retrieval",
            "matched": False,
            "overview": overview,
            "passages": [],
            "warnings": warnings or ["No readable text was extracted from this document."],
        }

    if overview:
        selected_indexes = _overview_indexes(len(chunks), top_k)
        scores = [0.0] * len(chunks)
    else:
        scores = _bm25_scores(question, [text for _, text in chunks])
        selected_indexes = [
            index
            for index, score in sorted(
                enumerate(scores), key=lambda item: item[1], reverse=True
            )[:top_k]
            if score > 0
        ]

    passages: list[Passage] = [
        {
            "citation": f"{path.name}, {chunks[index][0]}",
            "score": round(scores[index], 4),
            "text": chunks[index][1],
        }
        for index in selected_indexes
    ]
    return {
        "source": path.name,
        "retrieval_method": "BM25 sparse keyword retrieval",
        "matched": bool(passages),
        "overview": overview,
        "passages": passages,
        "warnings": warnings,
    }
