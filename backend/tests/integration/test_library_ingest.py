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
