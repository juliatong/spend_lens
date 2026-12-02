import sqlite3

import numpy as np
import pytest
from fakes import FakeVoyage

from spend_lens.embed import embed, unit

VECTORS = {"cashback": [3.0, 4.0], "warranty": [0.0, 2.0]}


def test_vectors_are_unit_length_and_in_order():
    out = embed(["warranty", "cashback"], "document", client=FakeVoyage(VECTORS))
    assert np.allclose(out[0], [0, 1]) and np.allclose(out[1], [0.6, 0.8])


def test_input_type_is_passed_to_voyage():
    fake = FakeVoyage(VECTORS)
    embed(["cashback"], "query", client=fake)
    assert fake.calls == [(["cashback"], "query")]


def test_duplicates_are_embedded_once():
    fake = FakeVoyage(VECTORS)
    embed(["cashback", "cashback"], "document", client=fake)
    assert fake.calls == [(["cashback"], "document")]


def test_cache_means_no_second_call():
    cache, fake = sqlite3.connect(":memory:"), FakeVoyage(VECTORS)
    first = embed(["cashback", "warranty"], "document", client=fake, cache=cache)
    again = embed(["warranty", "cashback"], "document", client=fake, cache=cache)
    assert len(fake.calls) == 1
    assert np.allclose(again[1], first[0])


def test_query_and_document_are_cached_apart():
    cache, fake = sqlite3.connect(":memory:"), FakeVoyage(VECTORS)
    embed(["cashback"], "document", client=fake, cache=cache)
    embed(["cashback"], "query", client=fake, cache=cache)
    assert [c[1] for c in fake.calls] == ["document", "query"]


def test_unit_leaves_a_zero_vector_alone():
    assert np.allclose(unit([0, 0]), [0, 0])


@pytest.mark.parametrize("v", [[3, 4], [1, 1, 1]])
def test_unit_has_length_one(v):
    assert np.isclose(np.linalg.norm(unit(v)), 1)
