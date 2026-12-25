import asyncio
from urllib.parse import urlsplit

import pytest

from app.library.connectors import clean_markdown
from app.library.ingest import text_to_blocks
from app.library.sources import SOURCES


US_GOV = "Public domain (US government work)"
LICENSE_BY_HOST = {
    "en.wikipedia.org": "CC BY-SA 4.0",
    "developer.mozilla.org": "CC BY-SA 2.5",
    "intro.quantecon.org": "CC BY-SA 4.0",
    "openintro-ims.netlify.app": "CC BY-SA 3.0",
    "history.state.gov": "CC0 1.0",
    "www.archives.gov": "CC0 1.0",
    "www.energy.gov": US_GOV,
    "www.genome.gov": US_GOV,
    "training.seer.cancer.gov": US_GOV,
    "www.bls.gov": US_GOV,
}


def test_source_list_is_sane():
    slugs = [s.slug for s in SOURCES]
    assert len(slugs) == len(set(slugs)) >= 15
    for s in SOURCES:
        assert s.kind in {"wikipedia", "markdown", "html"}
        assert s.url.startswith("https://") and s.license_url.startswith("https://")
        assert s.license and s.attribution and s.title and s.subject and s.fetch_ref
        # each site's own licence, checked by hand; a new site or licence has to be added here on purpose
        assert s.license == LICENSE_BY_HOST[urlsplit(s.url).netloc], s.slug
        if s.kind == "markdown":
            assert s.fetch_ref.startswith("https://raw.githubusercontent.com/mdn/content/")
            assert s.url.startswith("https://developer.mozilla.org/en-US/docs/")
        elif s.kind == "html":
            assert s.fetch_ref == s.url  # students are shown the very page the text came from
        else:
            assert s.url.startswith("https://en.wikipedia.org/wiki/")
    assert {"Biology", "Physics", "Maths", "Chemistry", "History", "Economics", "Computing"} <= {s.subject for s in SOURCES}


def test_clean_markdown_strips_front_matter_macros_comments_and_links():
    raw = ('---\ntitle: Functions\nslug: x\n---\n\n{{JSSidebar("Guide")}}\n\n'
           '## Defining functions\n\nA function is a {{jsxref("Function", "block")}} of code. '
           'See [the guide](/en-US/docs/Web) for more.<!-- hidden -->\n\n\n\nDone.')
    out = clean_markdown(raw)
    assert "title:" not in out and "{{" not in out and "hidden" not in out and "](" not in out
    assert "## Defining functions" in out
    assert "the guide for more." in out
    assert "\n\n\n" not in out


def test_text_to_blocks_tracks_headings():
    text = "Intro paragraph.\n\n== Light reactions ==\n\nChlorophyll absorbs light.\n\n## Calvin cycle\n\nCO2 is fixed."
    blocks = text_to_blocks(text)
    assert [(b.heading, b.text) for b in blocks] == [
        (None, "Intro paragraph."),
        ("Light reactions", "Chlorophyll absorbs light."),
        ("Calvin cycle", "CO2 is fixed."),
    ]


class _Row:
    def __init__(self, status="ready", content_hash=None):
        self.id, self.status, self.content_hash, self.error, self.fetched_at = "r1", status, content_hash, None, None


class _Session:
    def __init__(self):
        self.commits = 0
        self.executed = 0
        self.added = []

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        pass

    async def execute(self, *_):
        self.executed += 1

    def add_all(self, items):
        self.added.extend(items)

    async def get(self, *_):
        return None


def test_unchanged_text_is_skipped_without_touching_chunks():
    import hashlib

    from app.ingestion.embedder import HashEmbedder
    from app.library.ingest import ingest_source

    text = "Same text.\n\nStill the same."
    row = _Row("ready", hashlib.sha256(text.encode()).hexdigest())

    async def fetch(_src):
        return text

    session = _Session()
    result = asyncio.run(ingest_source(session, row, SOURCES[0], HashEmbedder(1024), fetch))
    assert result == "skipped"
    assert session.executed == 0 and session.added == []
    assert row.fetched_at is not None


def test_changed_text_replaces_chunks_and_sets_hash():
    from app.ingestion.embedder import HashEmbedder
    from app.library.ingest import ingest_source

    async def fetch(_src):
        return "New text.\n\nAnother paragraph."

    row, session = _Row("ready", "old-hash"), _Session()
    assert asyncio.run(ingest_source(session, row, SOURCES[0], HashEmbedder(1024), fetch)) == "updated"
    assert session.executed == 1 and len(session.added) >= 1
    assert row.content_hash != "old-hash" and row.status == "ready" and row.error is None


@pytest.mark.parametrize("exc", [RuntimeError("boom"), ValueError("bad")])
def test_fetch_failure_is_reported_not_raised(exc):
    from app.ingestion.embedder import HashEmbedder
    from app.library.ingest import ingest_source

    async def fetch(_src):
        raise exc

    assert asyncio.run(ingest_source(_Session(), _Row("pending"), SOURCES[0], HashEmbedder(1024), fetch)) == "failed"


async def test_wikipedia_is_not_contacted_without_a_contact(monkeypatch):
    from app.config import get_settings
    from app.library import connectors

    def _no_network(*a, **k):
        raise AssertionError("must not open a connection")

    monkeypatch.setattr(get_settings(), "library_contact", " ")
    monkeypatch.setattr(connectors.httpx, "AsyncClient", _no_network)
    with pytest.raises(connectors.FetchError, match="STUDYGPT_LIBRARY_CONTACT"):
        await connectors.fetch_source(next(s for s in SOURCES if s.kind == "wikipedia"))


def test_user_agent_is_one_line_and_names_the_contact():
    from app.library.connectors import user_agent

    assert user_agent("a@b.example\r\nX-Evil: 1") == "StudyGPT-Library/1.0 (a@b.example X-Evil: 1)"
    assert "educational" in user_agent(None)
