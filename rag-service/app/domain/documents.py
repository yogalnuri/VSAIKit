"""Document rules: which files can be ingested and how text is split into chunks."""

import re

SUPPORTED_SUFFIXES = (".md", ".txt")
DEFAULT_MAX_CHARS = 1200
DEFAULT_OVERLAP = 150
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n")


class UnsupportedDocument(ValueError):
    """The source name or content cannot be ingested."""


def check_source_name(source_name: str) -> str:
    name = source_name.strip()
    if not name or not name.lower().endswith(SUPPORTED_SUFFIXES):
        raise UnsupportedDocument("Solo se admiten documentos .md y .txt.")
    return name


def chunk_text(text: str, max_chars: int = DEFAULT_MAX_CHARS, overlap: int = DEFAULT_OVERLAP) -> list[str]:
    if overlap >= max_chars:
        raise ValueError("overlap debe ser menor que max_chars.")
    paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT.split(text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(paragraph) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(_hard_split(paragraph, max_chars, overlap))
            continue
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            current = paragraph
    if current:
        chunks.append(current)
    return chunks


def _hard_split(paragraph: str, max_chars: int, overlap: int) -> list[str]:
    step = max_chars - overlap
    pieces = []
    for start in range(0, len(paragraph), step):
        pieces.append(paragraph[start:start + max_chars])
        if start + max_chars >= len(paragraph):
            break
    return pieces
