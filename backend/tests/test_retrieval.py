import pytest

from app.retrieval import rrf_fuse


def test_rrf_rewards_agreement_between_rankers():
    scores = rrf_fuse({"vector": ["a", "b", "c"], "fulltext": ["b", "d"]}, k=60)
    assert scores["b"] == pytest.approx(1 / 62 + 1 / 61)  # ranks 2 and 1
    ranked = sorted(scores, key=scores.get, reverse=True)
    assert ranked[0] == "b"  # found by both beats a top-1 found by one
    assert set(ranked) == {"a", "b", "c", "d"}


def test_rrf_empty():
    assert rrf_fuse({"vector": [], "fulltext": []}) == {}


async def test_search_requires_auth_and_validates_input(client, auth):
    assert (await client.get("/search", params={"q": "x"})).status_code == 401
    assert (await client.get("/search", params={"q": ""}, headers=auth)).status_code == 422
    assert (await client.get("/search", params={"q": "x" * 501}, headers=auth)).status_code == 422
    assert (await client.get("/search", params={"q": "x", "k": 0}, headers=auth)).status_code == 422
    assert (await client.get("/search", params={"q": "x", "k": 21}, headers=auth)).status_code == 422
