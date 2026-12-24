from evals.retrieval_eval import evaluate, load_data
from app.ingestion.embedder import HashEmbedder


def test_golden_set_is_well_formed():
    d = load_data()
    topics = {p["topic"] for p in d["passages"]}
    assert len({p["id"] for p in d["passages"]}) == len(d["passages"])
    assert all(q["topic"] in topics for q in d["queries"]), "every query needs a passage on its topic"
    assert {"en", "ur", "ar"} <= {q["lang"] for q in d["queries"]}


def test_harness_metrics_are_consistent_and_hash_is_a_weak_baseline():
    r = evaluate(HashEmbedder(1024), load_data())
    o = r["overall"]
    assert o["n"] == len(load_data()["queries"])
    assert 0 <= o["recall@1"] <= o["recall@3"] <= 1 and 0 <= o["mrr"] <= 1
    assert o["recall@1"] <= o["mrr"]  # MRR can only be >= recall@1
    # The hash baseline has no cross-lingual ability: it must not solve the cross-lingual queries,
    # otherwise the eval cannot tell a real multilingual model from keyword overlap.
    assert r["by_query_lang"]["ur"]["recall@1"] < 1.0
