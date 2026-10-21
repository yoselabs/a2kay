"""tests/_shard.py: `A2KAY_TEST_SHARD=i/n` splits the suite into n disjoint slices that cover it."""

from __future__ import annotations

import pytest

from tests._shard import parse, shard_of


@pytest.mark.parametrize(
    ("spec", "expected"),
    [("1/1", (1, 1)), ("2/3", (2, 3)), ("3/3", (3, 3))],
)
def test_a_shard_spec_reads_as_index_and_count(spec: str, expected: tuple[int, int]) -> None:
    assert parse(spec) == expected


@pytest.mark.parametrize("spec", ["0/3", "4/3", "3", "a/b", "1/0", "-1/3", "1/3/5"])
def test_a_malformed_shard_spec_is_refused_naming_the_form(spec: str) -> None:
    with pytest.raises(ValueError, match="expected i/n"):
        parse(spec)


def test_every_key_lands_in_exactly_one_shard_and_the_shards_come_out_near_equal() -> None:
    keys = [f"tests/test_x.py::test_{i}" for i in range(3000)]
    sizes = dict.fromkeys((1, 2, 3), 0)
    for key in keys:
        shard = shard_of(key, 3)
        assert shard == shard_of(key, 3)
        sizes[shard] += 1
    assert sum(sizes.values()) == len(keys)
    assert min(sizes.values()) > 900
