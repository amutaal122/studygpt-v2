import shutil

import pymupdf
import pytest

from app.ingestion.ocr import Ocr
from app.ingestion.parsers import NoTextFound, parse_file, parse_file_ex


class FakeOcr:
    """Stands in for Tesseract: returns scripted text per call."""

    def __init__(self, texts, available=True, max_pages=100):
        self.texts, self.available, self.max_pages, self.calls = list(texts), available, max_pages, 0

    def read_page(self, page):
        self.calls += 1
        return self.texts.pop(0) if self.texts else ""


def mixed_pdf(path, n_scanned=1):
    """Page 1 has real text; the next `n_scanned` pages are blank (as an image-only scan looks to get_text)."""
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "This page has selectable text about photosynthesis.")
    for _ in range(n_scanned):
        d.new_page()
    d.save(path)
    return path


def test_scanned_pages_are_read_by_ocr_and_keep_their_page_numbers(tmp_path):
    ocr = FakeOcr(["Scanned page text about ribosomes."])
    blocks = parse_file(mixed_pdf(tmp_path / "a.pdf"), "pdf", ocr)
    assert [(b.page, b.text[:20]) for b in blocks] == [(1, "This page has select"), (2, "Scanned page text ab")]
    assert ocr.calls == 1  # the text page was not OCR'd


def test_fully_scanned_pdf_without_ocr_fails_with_a_clear_message(tmp_path):
    d = pymupdf.open()
    d.new_page()
    d.save(tmp_path / "s.pdf")
    for ocr in (None, FakeOcr([], available=False)):
        with pytest.raises(NoTextFound, match="scanned.*OCR is not available|OCR"):
            parse_file(tmp_path / "s.pdf", "pdf", ocr)


def test_ocr_that_reads_nothing_gives_a_plain_message(tmp_path):
    d = pymupdf.open()
    d.new_page()
    d.save(tmp_path / "s.pdf")
    with pytest.raises(NoTextFound, match="No readable text"):
        parse_file(tmp_path / "s.pdf", "pdf", FakeOcr([""]))


def test_page_cap_skips_the_rest_and_says_so(tmp_path):
    ocr = FakeOcr(["one", "two", "three"], max_pages=2)
    res = parse_file_ex(mixed_pdf(tmp_path / "a.pdf", n_scanned=4), "pdf", ocr)
    assert ocr.calls == 2 and [b.page for b in res.blocks] == [1, 2, 3]
    assert res.notes == ["Only the first 2 scanned pages were read; 2 more were skipped."]


def test_language_setting_is_validated_and_only_installed_packs_are_used(monkeypatch):
    for bad in ("eng; rm -rf /", "eng urd", "", "eng+"):
        with pytest.raises(ValueError):
            Ocr(bad)
    o = Ocr("eng+urd+ara", binary="tesseract")
    monkeypatch.setattr(o, "_installed", lambda: {"eng", "osd", "urd"})
    assert o.languages == "eng+urd" and o.available
    none = Ocr("urd", binary="tesseract")
    monkeypatch.setattr(none, "_installed", lambda: {"eng"})
    assert none.languages is None and not none.available and none.read_page(object()) == ""


def test_ocr_is_unavailable_without_the_tesseract_program():
    o = Ocr("eng", binary="")
    o._binary = None
    assert not o.available


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_real_tesseract_reads_a_scanned_page(tmp_path):
    src = pymupdf.open()
    src.new_page(width=600, height=300).insert_text((40, 120), "Photosynthesis makes glucose", fontsize=28)
    pix = src[0].get_pixmap(dpi=200)
    scan = pymupdf.open()
    scan.new_page(width=600, height=300).insert_image(pymupdf.Rect(0, 0, 600, 300), pixmap=pix)
    scan.save(tmp_path / "scan.pdf")  # an image-only PDF: no selectable text
    blocks = parse_file(tmp_path / "scan.pdf", "pdf", Ocr("eng"))
    assert "glucose" in blocks[0].text.lower() and blocks[0].page == 1


async def test_ingest_scanned_pdf_end_to_end_with_notes_and_clear_failure(sessionmaker, tmp_path):
    from sqlalchemy import select

    from app.ingestion.embedder import HashEmbedder
    from app.ingestion.service import ingest_document
    from app.models import Chunk, Document, User

    async def make(doc_id, path):
        async with sessionmaker() as s:
            if await s.get(User, "u1") is None:
                s.add(User(id="u1", plan_code="free"))
                await s.flush()
            s.add(Document(id=doc_id, user_id="u1", filename="s.pdf", extension="pdf", size_bytes=1,
                           sha256=doc_id.ljust(64, "x"), storage_path=str(path)))
            await s.commit()

    await make("ok", mixed_pdf(tmp_path / "a.pdf", n_scanned=3))
    blank = pymupdf.open()
    blank.new_page()
    blank.save(tmp_path / "b.pdf")
    await make("blank", tmp_path / "b.pdf")
    async with sessionmaker() as s:
        await ingest_document(s, "ok", HashEmbedder(1024), ocr=FakeOcr(["Ribosomes build proteins."] * 3, max_pages=1))
        await ingest_document(s, "blank", HashEmbedder(1024), ocr=None)
    async with sessionmaker() as s:
        ok, blank_doc = await s.get(Document, "ok"), await s.get(Document, "blank")
        pages = [c.page for c in (await s.execute(select(Chunk).where(Chunk.document_id == "ok").order_by(Chunk.ordinal))).scalars()]
    assert ok.status == "ready" and ok.error == "Only the first 1 scanned pages were read; 2 more were skipped."
    assert pages == [1, 2]
    assert blank_doc.status == "failed" and "OCR" in blank_doc.error
