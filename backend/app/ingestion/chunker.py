"""Heading-aware chunking. Slides stay one chunk each; page/slide and heading metadata are preserved."""

from dataclasses import dataclass

from app.ingestion.parsers import Block


@dataclass
class ChunkData:
    text: str
    page: int | None
    heading: str | None


def _split_long(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    parts, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):  # prefer to break at whitespace
            cut = text.rfind(" ", start + max_chars // 2, end)
            end = cut if cut != -1 else end
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [p for p in parts if p]


def chunk_blocks(blocks: list[Block], max_chars: int = 1500, overlap: int = 150) -> list[ChunkData]:
    chunks: list[ChunkData] = []
    buf: list[str] = []
    buf_key: tuple[int | None, str | None] | None = None
    buf_len = 0

    def flush() -> None:
        nonlocal buf, buf_len
        if buf:
            page, heading = buf_key  # type: ignore[misc]
            chunks.append(ChunkData("\n\n".join(buf), page, heading))
        buf, buf_len = [], 0

    for b in blocks:
        if b.is_slide:
            flush()
            for piece in _split_long(b.text, max_chars, overlap):
                chunks.append(ChunkData(piece, b.page, b.heading))
            continue
        key = (b.page, b.heading)
        if buf and (key != buf_key or buf_len + len(b.text) > max_chars):
            flush()
        buf_key = key
        if len(b.text) > max_chars:
            flush()
            for piece in _split_long(b.text, max_chars, overlap):
                chunks.append(ChunkData(piece, b.page, b.heading))
            continue
        buf.append(b.text)
        buf_len += len(b.text) + 2
    flush()
    return chunks
