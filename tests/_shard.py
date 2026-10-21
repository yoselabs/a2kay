"""One slice of the suite, so CI can run the gate's tests across several runners at once (a2kay-clhm).

The suite is CPU-bound: on a 4-core GitHub runner it took 7.5-12 min in one job. `A2KAY_TEST_SHARD=i/n`
keeps the tests of shard `i` (1-based) of `n` and deselects the rest; unset, every test runs. A test lands
by a stable hash of its node id, so the shards come out near equal without a durations file; tests of one
`xdist_group` land together, by the group's name, so a group's shared fixture is still built once.
"""

from __future__ import annotations

import zlib

SHARD_ENV = "A2KAY_TEST_SHARD"


def parse(spec: str) -> tuple[int, int]:
    """`"2/3"` -> `(2, 3)`; anything else is refused, naming the form."""
    index, sep, count = spec.partition("/")
    if sep and index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count):
        return int(index), int(count)
    msg = f"{SHARD_ENV}={spec!r}: expected i/n with 1 <= i <= n, e.g. 2/3"
    raise ValueError(msg)


def shard_of(key: str, count: int) -> int:
    """The 1-based shard a test's key (its group, else its node id) lands in."""
    return zlib.crc32(key.encode()) % count + 1
