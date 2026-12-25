from app.chat.prompt import LIBRARY_NOTE, build_messages, format_sources
from app.chat.service import ChatRequest, _source_info
from app.library.search import LibraryHit
from app.retrieval import Hit


def _doc_hit() -> Hit:
    return Hit(chunk_id="c1", document_id="d1", filename="notes.pdf", page=3, heading="Cells", text="Cells divide.",
               score=0.1, similarity=0.8, matched_by=["vector"])


def _lib_hit() -> LibraryHit:
    return LibraryHit(chunk_id="c2", document_id="s1", filename="Photosynthesis", page=None, heading="Overview",
                      text="Plants convert light into chemical energy.", score=0.2, similarity=0.7,
                      matched_by=["vector", "fulltext"], source_slug="wiki-photosynthesis", title="Photosynthesis",
                      url="https://en.wikipedia.org/wiki/Photosynthesis", license="CC BY-SA 4.0",
                      attribution="Wikipedia contributors")


def test_use_library_defaults_to_off():
    assert ChatRequest(message="hi").use_library is False
    assert ChatRequest(message="hi", use_library=True).use_library is True


def test_document_citation_shape_is_unchanged():
    info = _source_info(1, _doc_hit())
    assert set(info) == {"n", "document_id", "filename", "page", "heading", "snippet", "similarity"}
    assert info["document_id"] == "d1" and info["filename"] == "notes.pdf"


def test_library_citation_carries_title_url_and_license():
    info = _source_info(2, _lib_hit())
    assert info["library"] is True and info["document_id"] is None
    assert info["title"] == "Photosynthesis" and info["url"].startswith("https://")
    assert info["license"] == "CC BY-SA 4.0" and info["attribution"] == "Wikipedia contributors"
    assert info["n"] == 2 and info["snippet"].startswith("Plants convert")


def test_document_sources_are_formatted_as_before():
    out = format_sources([_doc_hit()])
    assert out.startswith('<source id="1" file="notes.pdf" page="3" heading="Cells">')
    assert "origin" not in out


def test_library_sources_are_labelled_with_title_license_and_origin():
    out = format_sources([_doc_hit(), _lib_hit()])
    assert 'id="2" file="Photosynthesis (CC BY-SA 4.0)" origin="open-library"' in out


def test_prompt_is_identical_without_library_and_notes_it_with_library():
    hits = [_doc_hit()]
    base = build_messages("q", hits, [], use_sources=True)
    assert build_messages("q", hits, [], use_sources=True, library=False) == base
    assert LIBRARY_NOTE not in base[0]["content"]
    with_lib = build_messages("q", [_doc_hit(), _lib_hit()], [], use_sources=True, library=True)
    assert LIBRARY_NOTE in with_lib[0]["content"]
    # the note is only for source-grounded answers
    assert LIBRARY_NOTE not in build_messages("q", [], [], use_sources=False, library=True)[0]["content"]


async def test_library_endpoints_require_auth_and_validate_input(client, auth):
    assert (await client.get("/library/sources")).status_code == 401
    assert (await client.get("/library/search", params={"q": "cells"})).status_code == 401
    assert (await client.get("/library/search", params={"q": "x"}, headers=auth)).status_code == 422
    assert (await client.get("/library/search", params={"q": "x" * 201}, headers=auth)).status_code == 422
    assert (await client.get("/library/search", params={"q": "cells", "limit": 0}, headers=auth)).status_code == 422
    assert (await client.get("/library/search", params={"q": "cells", "limit": 21}, headers=auth)).status_code == 422
