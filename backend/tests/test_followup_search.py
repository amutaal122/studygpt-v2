import json
import threading
from pathlib import Path

import pytest

from app.chat.context import OVERLAP_MIN, _head, _tail, overlap
from app.chat.followup import MAX_TOPIC_CHARS, plan_search
from app.ingestion.chunker import _split_long
from app.ingestion.embedder import CachedQueryEmbedder, HashEmbedder
from evals.followup_eval import evaluate, load_data, summary

TOPIC = [("user", "What is photosynthesis?"), ("assistant", "Plants turn light and water into glucose [1].")]


def as_history(case):
    return [("user", h) for h in case["history"]]


@pytest.mark.parametrize("message", [
    "explain it more", "simpler please", "give me 3 examples", "I still don't get it", "next one",
    "مزید وضاحت کریں", "ایک اور مثال دیں", "aur samjhao", "asaan alfaz mein batao", "اشرح أكثر", "أعطني مثالا"])
def test_a_bare_request_searches_the_topic_alone(message):
    assert plan_search(message, TOPIC).query == "What is photosynthesis?"


@pytest.mark.parametrize("message", ["why does that happen?", "What are the causes?", "یہ کیوں ہوتا ہے؟", "اس کے فوائد کیا ہیں؟",
                                     "iske faide batao", "iska formula kya hai?", "لماذا يحدث ذلك؟", "ما هي أسبابه؟"])
def test_a_bare_question_searches_topic_and_message(message):
    plan = plan_search(message, TOPIC)
    assert plan.query == f"What is photosynthesis?\n{message}" and plan.supported([])


@pytest.mark.parametrize("message", [
    "What is Ohm's law?", "What about Ohm's law?", "Can energy be destroyed?", "What is a line?", "What is work?",
    "Is it true that energy cannot be destroyed?", "Show that energy is conserved", "2+2", "What is life?",
    "What is inflation and what causes it?", "Explain osmosis. Make it simple", "عمل کیا ہے؟", "یہ بتائیں کہ افراط زر کیا ہے؟",
    "yeh batao ke inflation kya hai?", "ab mujhe binary search samjhao", "ما هو العمل؟", "ما هي الخلية؟"])
def test_a_question_with_its_own_topic_is_untouched(message):
    assert plan_search(message, TOPIC).query == message


def test_questions_from_the_other_golden_sets_are_never_taken_for_follow_ups():
    folder = Path(__file__).parents[1] / "evals"
    scope = json.loads((folder / "golden_scope.json").read_text(encoding="utf-8"))
    plain = json.loads((folder / "golden_retrieval.json").read_text(encoding="utf-8"))
    questions = [q["text"] for q in scope["in_scope"] + scope["out_of_scope"] + plain["queries"]]
    assert len(questions) > 80 and [q for q in questions if plan_search(q, TOPIC).query != q] == []


def test_new_words_must_belong_to_the_conversation_or_the_hits():
    plan = plan_search("How does temperature affect it?", TOPIC)
    assert plan.query.startswith("What is photosynthesis?") and not plan.supported(["Plants make glucose."])
    assert plan.supported(["Higher temperatures speed it up."])
    assert not plan.supported(["a", "b", "c", "temperature, far down the list"])
    assert plan_search("Does it need water?", TOPIC).supported([])  # the tutor's own answer mentioned water
    assert not plan_search("How do I cook it?", TOPIC).supported(["Plants make glucose."])


def test_an_unrelated_question_does_not_become_the_topic_of_the_next_follow_up():
    history = [*TOPIC, ("user", "How do I cook it?"), ("assistant", "Cook the leaves in water.")]
    assert not plan_search("explain more", history).supported(["Plants make glucose."])


def test_the_latest_topic_wins_and_greetings_and_requests_are_skipped():
    history = [*TOPIC, ("user", "State Ohm's law."), ("assistant", "V = IR"), ("user", "why?"), ("user", "thanks")]
    assert plan_search("explain it more", history).query == "State Ohm's law."
    assert plan_search("explain it more", []).query == "explain it more"
    assert plan_search("explain it more", [("assistant", "Hello")]).query == "explain it more"
    assert len(plan_search("why?", [("user", "osmosis " * 500)]).query) <= MAX_TOPIC_CHARS + 10


def test_eval_follow_ups_improve_and_the_rest_stays_the_same():
    data = load_data()
    ids = {p["id"] for p in data["passages"]}
    assert all(c["passage"] is None or c["passage"] in ids for c in data["cases"])
    assert {"en", "ur", "ru", "ar"} == {c["lang"] for c in data["cases"] if c["kind"] == "follow_up"}
    s = summary(evaluate(HashEmbedder(1024), data, 0.47))
    assert s["follow_up"]["after"]["recall@3"] > s["follow_up"]["before"]["recall@3"]
    for kind in ("standalone", "topic_change", "unrelated"):
        assert s[kind]["after"] == s[kind]["before"]


def test_overlap_matches_what_the_chunker_repeats():
    text = " ".join(f"word{i}" for i in range(400))
    a, b = _split_long(text, 1500, 150)[:2]
    n = overlap(a, b)
    assert 100 < n <= 150 and text.startswith(a + b[n:])
    assert overlap("the end", "end of it") == 0  # shorter than OVERLAP_MIN: a coincidence
    assert OVERLAP_MIN > 5


def test_trimming_keeps_whole_sentences_or_words():
    text = "One is here. The value is 3.5 metres. Three is long."
    assert _head(text, 28) == "One is here."  # not "... 3."
    assert _head("alpha beta gamma", 12) == "alpha beta" and _head("x" * 50, 10) == ""
    assert _tail(text, 30) == "Three is long." and _tail("alpha beta gamma", 8) == "gamma"


class Counting:
    dim, name = 2, "counting"

    def __init__(self):
        self.queries, self.docs = [], 0

    def embed_query(self, text):
        self.queries.append(text)
        return [float(len(text)), 0.1]

    def embed_documents(self, texts):
        self.docs += len(texts)
        return [[0.0, 1.0] for _ in texts]


def test_query_cache_reuses_is_bounded_and_never_keeps_documents():
    inner = Counting()
    emb = CachedQueryEmbedder(inner, size=2)
    first = emb.embed_query("a")
    first[0] = 99.0  # a caller changing its copy must not change the cache
    assert emb.embed_query("a") == [1.0, 0.1] and inner.queries == ["a"]
    emb.embed_query("bb"), emb.embed_query("a"), emb.embed_query("ccc")  # "bb" is the oldest now
    emb.embed_query("a")
    assert inner.queries == ["a", "bb", "ccc"]
    emb.embed_query("bb")
    assert inner.queries[-1] == "bb" and len(emb._seen) == 2
    emb.embed_documents(["a"]), emb.embed_documents(["a"])
    assert inner.docs == 2 and (emb.name, emb.dim) == ("counting", 2)


def test_query_cache_survives_many_threads():
    emb = CachedQueryEmbedder(HashEmbedder(64), size=5)
    want = {f"text {i}": HashEmbedder(64).embed_query(f"text {i}") for i in range(12)}
    wrong = []

    def work():
        for _ in range(40):
            for t, v in want.items():
                if emb.embed_query(t) != v:
                    wrong.append(t)

    threads = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not wrong and len(emb._seen) <= 5


def test_a_failed_embedding_is_not_remembered():
    class Flaky(Counting):
        def embed_query(self, text):
            if not self.queries:
                self.queries.append(text)
                raise RuntimeError("out of memory")
            return super().embed_query(text)

    emb = CachedQueryEmbedder(Flaky())
    with pytest.raises(RuntimeError):
        emb.embed_query("a")
    assert emb.embed_query("a") == [1.0, 0.1]
