def split_document(
    source_name: str, content: str, chunk_size: int, overlap: int
) -> list[str]:
    if not source_name.strip() or len(source_name) > 255:
        raise ValueError("Source name must contain 1 to 255 characters")
    if not content.strip():
        raise ValueError("Document content must not be empty")
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk size must be positive and overlap smaller than chunk size")

    chunks = []
    start = 0
    while start < len(content):
        end = min(start + chunk_size, len(content))
        chunks.append(content[start:end])
        if end == len(content):
            break
        start = end - overlap
    return chunks
