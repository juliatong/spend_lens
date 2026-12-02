import sqlite3

import pytest
import voyageai
from fakes import FakeVoyage

from spend_lens.chunking import Chunk
from spend_lens.embed import unit
from spend_lens.research_scoring import recall
from spend_lens.search import (fts_query, hybrid_search, keyword_search, rebuild, rrf, search,
                               vector_search)

CHUNKS = [
    Chunk("w#0", "w", "Warranty period", "BW-700 wireless headphones: 24 months."),
    Chunk("w#1", "w", "Warranty period", "BW-800 wireless earbuds: 6 months."),
    Chunk("w#2", "w", "How to claim", "Email your proof of purchase."),
]


def index(chunks=CHUNKS):
    conn = sqlite3.connect(":memory:")
    rebuild(conn, chunks)
    return conn


def test_query_is_plain_words_joined_by_or():
    assert fts_query("What's the BW-700's fee?") == '"what" OR "s" OR "the" OR "bw" OR "700" OR "fee"'


def test_exact_code_ranks_its_own_chunk_first():
    assert keyword_search(index(), "How long is the warranty on the BW-800?")[0].id == "w#1"


def test_no_shared_word_finds_nothing():
    assert keyword_search(index(), "Is there a charge abroad?") == []


def test_k_limits_results_and_punctuation_only_is_empty():
    assert len(keyword_search(index(), "wireless", k=1)) == 1
    assert keyword_search(index(), "?!") == []


def test_ties_keep_the_same_order_whatever_k():
    tied = [Chunk(f"t#{i}", "t", "", "same words here") for i in range(8)]
    conn = index(tied)
    full = [c.id for c in keyword_search(conn, "same", k=8)]
    assert all([c.id for c in keyword_search(conn, "same", k=k)] == full[:k] for k in range(1, 8))


def test_rebuild_replaces_instead_of_adding():
    conn = index()
    rebuild(conn, CHUNKS[:1])
    assert [c.id for c in keyword_search(conn, "wireless")] == ["w#0"]


def test_recall_is_found_over_needed():
    assert recall(["24 months"], CHUNKS[:1]) == 1
    assert recall(["6 months"], CHUNKS[:1]) == 0
    assert recall(["24 months", "6 months"], CHUNKS[:1]) == 0.5
    assert recall(["24   months"], CHUNKS[:1]) == 1  # spacing is not content


# --- meaning search and the hybrid merge (S3) ---

MEANING = [unit([1, 0]), unit([0.9, 0.1]), unit([0, 1])]  # w#0 and w#1 close together, w#2 far


def meaning_index():
    conn = sqlite3.connect(":memory:")
    rebuild(conn, CHUNKS, MEANING)
    return conn


def test_vector_search_ranks_closest_first():
    assert [c.id for c in vector_search(meaning_index(), unit([0, 1]))] == ["w#2", "w#1", "w#0"]


def test_vector_search_needs_vectors():
    assert vector_search(index(), unit([1, 0])) == []


def test_rrf_matches_the_hand_worked_example():
    a, b, c = CHUNKS
    # a: 1/61 + 1/62 (high in both); b: 1/61 (top of one list); c: 1/62 (second in one list)
    assert [x.id for x in rrf([a, c], [b, a])] == ["w#0", "w#1", "w#2"]
    assert [x.id for x in rrf([a], [c, b, a], k=2)] == ["w#0", "w#2"]


def test_hybrid_finds_a_synonym_keyword_search_misses():
    conn = meaning_index()
    question = "How do I send in my headset?"  # no word shared with "Email your proof of purchase."
    assert keyword_search(conn, question) == []
    assert hybrid_search(conn, question, unit([0, 1]), k=1)[0].id == "w#2"


# --- search(): the entry point /research will call ---

HEADSET = "How do I send in my headset?"  # meaning finds w#2; keyword finds nothing


def test_search_defaults_to_meaning(monkeypatch):
    monkeypatch.delenv("SPENDLENS_SEARCH", raising=False)
    found = search(meaning_index(), HEADSET, k=1, client=FakeVoyage({HEADSET: [0, 1]}))
    assert (found.method, found.fallback, [c.id for c in found.chunks]) == ("meaning", None, ["w#2"])


def test_search_method_comes_from_the_setting(monkeypatch):
    monkeypatch.setenv("SPENDLENS_SEARCH", "keyword")
    fake = FakeVoyage()
    assert search(meaning_index(), "wireless", client=fake).method == "keyword"
    assert fake.calls == []  # keyword never pays for an embedding


def test_voyage_failure_falls_back_to_keyword_and_says_why():
    fake = FakeVoyage(error=voyageai.error.RateLimitError("3 RPM"))
    found = search(meaning_index(), "BW-800 warranty", method="meaning", client=fake)
    assert (found.method, found.fallback, found.chunks[0].id) == ("keyword", "RateLimitError", "w#1")


def test_index_without_vectors_falls_back_without_calling_voyage():
    fake = FakeVoyage()
    found = search(index(), "BW-800 warranty", method="meaning", client=fake)
    assert (found.method, found.fallback, fake.calls) == ("keyword", "index has no vectors", [])


def test_hybrid_is_still_available():
    assert search(meaning_index(), HEADSET, method="hybrid", client=FakeVoyage({HEADSET: [0, 1]})).method == "hybrid"


def test_unknown_method_is_refused():
    with pytest.raises(ValueError):
        search(index(), "x", method="fuzzy")
