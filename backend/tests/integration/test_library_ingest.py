from sqlalchemy import func, select

from app.ingestion.embedder import HashEmbedder
from app.library.refresh import refresh_all
from app.library.sources import SOURCES
from app.models import LibraryChunk, LibrarySource

SUBSET = SOURCES[:3]


def _fetcher(texts: dict[str, str], fail: set[str] = frozenset()):
    async def fetch(src):
        if src.slug in fail:
            raise RuntimeError("down")
        return texts[src.slug]
    return fetch


async def test_refresh_indexes_skips_unchanged_updates_changed_and_isolates_failures(pg_sessionmaker):
    texts = {s.slug: f"{s.title} is a topic.\n\n== Details ==\n\nMore about {s.title}." for s in SUBSET}
    emb = HashEmbedder(1024)
    async with pg_sessionmaker() as s:
        first = await refresh_all(s, emb, _fetcher(texts, fail={SUBSET[2].slug}), sources=SUBSET)
        assert first == {"updated": 2, "skipped": 0, "failed": 1}
        failed = (await s.execute(select(LibrarySource).where(LibrarySource.slug == SUBSET[2].slug))).scalar_one()
        assert failed.status == "failed" and failed.error

        second = await refresh_all(s, emb, _fetcher(texts), sources=SUBSET)
        assert second == {"updated": 1, "skipped": 2, "failed": 0}

        texts[SUBSET[0].slug] += "\n\nA new paragraph."
        third = await refresh_all(s, emb, _fetcher(texts), sources=SUBSET)
        assert third == {"updated": 1, "skipped": 2, "failed": 0}
        n = (await s.execute(select(func.count(LibraryChunk.id)))).scalar_one()
        assert n >= 3


async def test_a_database_error_or_past_failure_does_not_stick(pg_sessionmaker):
    """A bad row must not abort the sources after it, and a source that recovers loses its error."""
    from sqlalchemy import select

    from app.library.refresh import refresh_all
    from app.library.sources import SOURCES
    from app.models import LibrarySource
    from tests.integration.test_search import EMB

    three, mode = SOURCES[:3], {"bad": "Broken \x00 text for the database."}

    async def fetch(src):
        return mode["bad"] if src is three[0] and mode["bad"] else f"{src.title} is a subject students study in school."

    async with pg_sessionmaker() as s:
        assert await refresh_all(s, EMB, fetch, three) == {"updated": 2, "skipped": 0, "failed": 1}
        mode["bad"] = None
        assert await refresh_all(s, EMB, fetch, three) == {"updated": 1, "skipped": 2, "failed": 0}
        row = (await s.execute(select(LibrarySource).where(LibrarySource.slug == three[1].slug))).scalar_one()
        row.error = "TimeoutError: once"
        await s.commit()
        assert (await refresh_all(s, EMB, fetch, three))["skipped"] == 3
    async with pg_sessionmaker() as s:
        assert all(e is None for e in (await s.execute(select(LibrarySource.error))).scalars())
