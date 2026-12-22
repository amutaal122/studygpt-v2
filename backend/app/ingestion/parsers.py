"""Extract text blocks with page/slide and heading metadata from uploaded files."""

import re
from dataclasses import dataclass
from pathlib import Path


class UnsupportedFormat(Exception):
    pass


class NoTextFound(Exception):
    pass


@dataclass
class Block:
    text: str
    page: int | None = None  # page (PDF) or slide (PPTX) number, 1-based
    heading: str | None = None
    is_slide: bool = False  # slides are kept as one chunk each


def _parse_txt(path: Path) -> list[Block]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # Windows/old-Mac line endings
    return [Block(p.strip()) for p in re.split(r"\n\s*\n", text) if p.strip()]


def _parse_pdf(path: Path) -> list[Block]:
    import pymupdf

    blocks: list[Block] = []
    with pymupdf.open(path) as pdf:
        for i, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if text:
                blocks.append(Block(text, page=i))
    return blocks  # scanned pages yield no text; OCR is a later step (Pro feature)


def _parse_docx(path: Path) -> list[Block]:
    from docx import Document

    blocks: list[Block] = []
    heading: str | None = None
    for p in Document(str(path)).paragraphs:
        text = p.text.strip()
        if not text:
            continue
        style = (p.style.name or "") if p.style is not None else ""
        if style.lower().startswith(("heading", "title")):
            heading = text
            continue
        blocks.append(Block(text, heading=heading))
    return blocks


def _parse_pptx(path: Path) -> list[Block]:
    from pptx import Presentation

    blocks: list[Block] = []
    for i, slide in enumerate(Presentation(str(path)).slides, start=1):
        title = slide.shapes.title.text.strip() if slide.shapes.title is not None and slide.shapes.title.has_text_frame else None
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t and t != title:
                    parts.append(t)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"Notes: {notes}")
        text = "\n".join(parts) or (title or "")
        if text:
            blocks.append(Block(text, page=i, heading=title, is_slide=True))
    return blocks


_PARSERS = {"txt": _parse_txt, "pdf": _parse_pdf, "docx": _parse_docx, "pptx": _parse_pptx}


def parse_file(path: str | Path, ext: str) -> list[Block]:
    ext = ext.lower()
    if ext in ("doc", "ppt"):
        raise UnsupportedFormat(f"Legacy .{ext} files are not supported yet. Please save as .{ext}x and re-upload.")
    parser = _PARSERS.get(ext)
    if parser is None:
        raise UnsupportedFormat(f"Unsupported file type: {ext}")
    blocks = parser(Path(path))
    if not blocks:
        raise NoTextFound("No extractable text found (scanned documents need OCR, which is not enabled yet).")
    return blocks
