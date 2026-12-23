"""Semantic quality of the real embedders. Slow: downloads the models on first run.

Run explicitly:  pytest -m embeddings
Skipped if sentence-transformers is not installed. A model that cannot be downloaded
(e.g. gated on Hugging Face and no token) is skipped, not failed.
"""

import math

import pytest

pytestmark = pytest.mark.embeddings
pytest.importorskip("sentence_transformers")

from app.ingestion.embedder import SentenceTransformerEmbedder  # noqa: E402

MODELS = [
    pytest.param(("BAAI/bge-m3", 1024), id="bge-m3"),
    pytest.param(("google/embeddinggemma-2", 768), id="embeddinggemma-2"),
]


@pytest.fixture(scope="module", params=MODELS)
def emb(request):
    name, dim = request.param
    try:
        e = SentenceTransformerEmbedder(name)
    except Exception as ex:  # noqa: BLE001  gated / offline / unsupported
        pytest.skip(f"{name} unavailable: {type(ex).__name__}: {str(ex)[:150]}")
    assert e.dim == dim
    return e


def cos(a, b):
    return sum(x * y for x, y in zip(a, b))  # vectors are normalized


def test_relevant_passage_beats_irrelevant(emb):
    q = emb.embed_query("How do plants make food from sunlight?")
    relevant, irrelevant = emb.embed_documents([
        "Photosynthesis is the process by which chloroplasts convert light energy into glucose.",
        "The French Revolution began in 1789 and reshaped European politics.",
    ])
    assert cos(q, relevant) > cos(q, irrelevant) + 0.05


def test_paraphrase_without_shared_keywords(emb):
    """The hash embedder cannot pass this: no word overlap, same meaning."""
    q = emb.embed_query("What organelle produces energy for the cell?")
    para, other = emb.embed_documents([
        "Mitochondria generate most of the cell's ATP.",
        "The treaty was signed after lengthy negotiations between the two nations.",
    ])
    assert cos(q, para) > cos(q, other)


def test_cross_lingual_urdu_query_finds_english_passage(emb):
    q = emb.embed_query("ضیائی تالیف کیا ہے؟")  # "What is photosynthesis?"
    match, other = emb.embed_documents([
        "Photosynthesis is how plants convert sunlight, water and carbon dioxide into glucose and oxygen.",
        "A mortgage is a loan secured by real estate.",
    ])
    assert cos(q, match) > cos(q, other)


def test_outputs_are_normalized_and_prefixes_applied(emb):
    v = emb.embed_query("unit length please")
    assert math.isclose(sum(x * x for x in v), 1.0, abs_tol=1e-3)
    assert emb.embed_query("x") != emb.embed_documents(["x"])[0] or not emb.profile.query_prefix
