import pymupdf as fitz
from docx import Document as DocxDocument
from pptx import Presentation
from sqlalchemy import select

from app.ingestion.chunker import chunk_blocks
from app.ingestion.embedder import HashEmbedder
from app.ingestion.parsers import Block, NoTextFound, UnsupportedFormat, parse_file
from app.ingestion.service import ingest_document
from app.models import Chunk, Document, User
import pytest


def test_chunker_keeps_slides_separate_and_keeps_metadata():
    blocks = [Block("Slide one body", page=1, heading="Intro", is_slide=True),
              Block("Slide two body", page=2, heading="Next", is_slide=True)]
    chunks = chunk_blocks(blocks)
    assert [(c.page, c.heading) for c in chunks] == [(1, "Intro"), (2, "Next")]


def test_chunker_merges_small_paragraphs_under_same_heading_and_splits_big():
    merged = chunk_blocks([Block("a" * 100, heading="H"), Block("b" * 100, heading="H")], max_chars=500)
    assert len(merged) == 1
    other_heading = chunk_blocks([Block("a", heading="H1"), Block("b", heading="H2")])
    assert len(other_heading) == 2
    big = chunk_blocks([Block("word " * 1000)], max_chars=500, overlap=50)
    assert len(big) > 5 and all(len(c.text) <= 500 for c in big)


def test_hash_embedder_is_deterministic_and_normalized():
    e = HashEmbedder(64)
    a, b = e.embed_documents(["photosynthesis in plants"]), e.embed_documents(["photosynthesis in plants"])
    assert a == b
    assert abs(sum(v * v for v in a[0]) - 1.0) < 1e-6


def test_get_embedder_rejects_dimension_mismatch_and_unknown_backend(monkeypatch):
    import app.ingestion.embedder as m

    monkeypatch.setattr(m, "_cached", None)
    monkeypatch.setattr(m, "HashEmbedder", lambda dim: type("E", (), {"dim": 8})())
    with pytest.raises(ValueError, match="dimension"):
        m.get_embedder("hash", "x", 1024)
    monkeypatch.setattr(m, "_cached", None)
    with pytest.raises(ValueError, match="Unknown"):
        m.get_embedder("nope", "x", 1024)


def test_parse_txt_pdf_docx_pptx(tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("First para.\n\nSecond para.", encoding="utf-8")
    assert [b.text for b in parse_file(txt, "txt")] == ["First para.", "Second para."]

    pdf = tmp_path / "a.pdf"
    d = fitz.open()
    d.new_page().insert_text((72, 72), "PDF page one text")
    d.new_page().insert_text((72, 72), "PDF page two text")
    d.save(pdf)
    blocks = parse_file(pdf, "pdf")
    assert [b.page for b in blocks] == [1, 2] and "page two" in blocks[1].text

    docx = tmp_path / "a.docx"
    doc = DocxDocument()
    doc.add_heading("Chapter 1", level=1)
    doc.add_paragraph("Body under chapter one.")
    doc.save(docx)
    blocks = parse_file(docx, "docx")
    assert blocks[0].heading == "Chapter 1" and blocks[0].text == "Body under chapter one."

    pptx = tmp_path / "a.pptx"
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Slide Title"
    slide.placeholders[1].text = "Slide bullet"
    prs.save(pptx)
    blocks = parse_file(pptx, "pptx")
    assert blocks[0].page == 1 and blocks[0].heading == "Slide Title" and blocks[0].is_slide


def test_parse_errors(tmp_path):
    with pytest.raises(UnsupportedFormat):
        parse_file(tmp_path / "x.doc", "doc")
    empty = tmp_path / "e.pdf"
    d = fitz.open()
    d.new_page()
    d.save(empty)
    with pytest.raises(NoTextFound):
        parse_file(empty, "pdf")


async def _make_doc(sessionmaker, path, ext):
    async with sessionmaker() as s:
        s.add(User(id="u1", plan_code="free"))
        s.add(Document(id="d1", user_id="u1", filename=f"f.{ext}", extension=ext, size_bytes=1,
                       sha256="x" * 64, storage_path=str(path)))
        await s.commit()


async def test_ingest_end_to_end_and_idempotent(sessionmaker, tmp_path):
    f = tmp_path / "n.txt"
    f.write_text("Mitochondria make energy.\n\nRibosomes make proteins.", encoding="utf-8")
    await _make_doc(sessionmaker, f, "txt")
    async with sessionmaker() as s:
        await ingest_document(s, "d1", HashEmbedder(1024))
        await ingest_document(s, "d1", HashEmbedder(1024))  # second run replaces, not duplicates
    async with sessionmaker() as s:
        doc = await s.get(Document, "d1")
        chunks = (await s.execute(select(Chunk).where(Chunk.document_id == "d1"))).scalars().all()
    assert doc.status == "ready" and doc.error is None
    assert len(chunks) == 1 and len(chunks[0].embedding) == 1024
    assert "Mitochondria" in chunks[0].text


async def test_ingest_failure_marks_document_failed(sessionmaker, tmp_path):
    f = tmp_path / "old.doc"
    f.write_bytes(b"legacy")
    await _make_doc(sessionmaker, f, "doc")
    async with sessionmaker() as s:
        await ingest_document(s, "d1", HashEmbedder(1024))
    async with sessionmaker() as s:
        doc = await s.get(Document, "d1")
    assert doc.status == "failed" and "Legacy" in doc.error


async def test_upload_enqueues_after_commit_and_detail_is_owner_only(client, auth):
    from app.main import app
    from app.routers.documents import get_enqueuer

    queued = []
    app.dependency_overrides[get_enqueuer] = lambda: queued.append
    r = await client.post("/documents", headers=auth, files={"file": ("n.txt", b"hello", "text/plain")})
    assert queued == [r.json()["id"]]
    assert (await client.get(f"/documents/{r.json()['id']}", headers=auth)).status_code == 200

    from tests.conftest import make_token
    other = {"Authorization": f"Bearer {make_token('someone-else')}"}
    assert (await client.get(f"/documents/{r.json()['id']}", headers=other)).status_code == 404
