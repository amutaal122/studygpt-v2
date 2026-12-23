"""Extract text blocks with page/slide and heading metadata from uploaded files."""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.ingestion.ocr import Ocr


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


@dataclass
class ParseResult:
    blocks: list[Block]
    notes: list[str] = field(default_factory=list)  # things the student should know, e.g. "only 100 pages were read"


_MIN_PAGE_TEXT = 10  # a page with fewer characters than this is treated as scanned


def _parse_txt(path: Path) -> list[Block]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    text = text.replace("\r\n", "\n").replace("\r", "\n")  # Windows/old-Mac line endings
    return [Block(p.strip()) for p in re.split(r"\n\s*\n", text) if p.strip()]


def _parse_pdf(path: Path, ocr: Ocr | None = None, notes: list[str] | None = None) -> list[Block]:
    import pymupdf

    blocks: list[Block] = []
    scanned = skipped = 0
    with pymupdf.open(path) as pdf:
        for i, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if len(text) < _MIN_PAGE_TEXT and ocr is not None and ocr.available:
                if scanned >= ocr.max_pages:
                    skipped += 1
                    continue
                scanned += 1
                text = ocr.read_page(page)
            if text:
                blocks.append(Block(text, page=i))
    if skipped and notes is not None:
        notes.append(f"Only the first {scanned} scanned pages were read; {skipped} more were skipped.")
    return blocks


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


def parse_file(path: str | Path, ext: str, ocr: Ocr | None = None) -> list[Block]:
    return parse_file_ex(path, ext, ocr).blocks


def parse_file_ex(path: str | Path, ext: str, ocr: Ocr | None = None) -> ParseResult:
    ext = ext.lower()
    if ext in ("doc", "ppt"):
        raise UnsupportedFormat(f"Legacy .{ext} files are not supported yet. Please save as .{ext}x and re-upload.")
    parser = _PARSERS.get(ext)
    if parser is None:
        raise UnsupportedFormat(f"Unsupported file type: {ext}")
    notes: list[str] = []
    blocks = parser(Path(path), ocr, notes) if ext == "pdf" else parser(Path(path))
    if not blocks:
        if ext == "pdf" and (ocr is None or not ocr.available):
            raise NoTextFound("This PDF looks scanned (no selectable text) and text recognition (OCR) is not "
                              "available on this server. Upload a text-based PDF or a DOCX/TXT version.")
        raise NoTextFound("No readable text found in this file.")
    return ParseResult(blocks, notes)
