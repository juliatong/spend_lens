import sqlite3

from spend_lens.chunking import Chunk
from spend_lens.research_scoring import recall
from spend_lens.search import fts_query, keyword_search, rebuild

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
