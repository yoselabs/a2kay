"""The weekly spot check: a clean sample passes, and a rotted, truncated or source-divergent object is named."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

import pytest
from any_objectstore import LocalStore

from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.discover import discover_sessions
from a2kay.packs.agent_sessions.verify import corrupt_message, run_verify
from tests.packs.agent_sessions._tree import write_session

if TYPE_CHECKING:
    from pathlib import Path


def _archived(tmp_path: Path, *ids: str) -> tuple[Path, LocalStore]:
    home, store = tmp_path / "h", LocalStore(tmp_path / "store")
    for sid in ids:
        write_session(home, sid)
    run_archive(discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None), store=store, state_dir=tmp_path / "state", batch=50)
    return home, store


def _verify(tmp_path: Path, store: LocalStore, home: Path | None = None, *, sample: int = 20):
    sessions = None
    if home is not None:
        sessions = {s.id: s for s in discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)}
    return run_verify(store, sample=sample, scratch=tmp_path / "scratch", rng=random.Random(1), sources=sessions)  # noqa: S311 - a seeded sample, not a secret


def _object_file(tmp_path: Path, key: str) -> Path:
    return tmp_path / "store" / key


def test_a_clean_sample_passes_and_is_compared_to_its_sources(tmp_path: Path) -> None:
    home, store = _archived(tmp_path, "a", "b", "c")

    report = _verify(tmp_path, store, home)

    assert (report.in_store, report.sampled, report.ok, report.corrupt) == (3, 3, 3, [])
    assert report.compared_to_source == 3
    assert not list((tmp_path / "scratch").iterdir())  # downloads are not kept


def test_the_sample_is_capped(tmp_path: Path) -> None:
    _, store = _archived(tmp_path, "a", "b", "c", "d")

    report = _verify(tmp_path, store, sample=2)

    assert (report.in_store, report.sampled, report.ok) == (4, 2, 2)


def test_a_rotted_object_is_named(tmp_path: Path) -> None:
    _, store = _archived(tmp_path, "a", "b")
    (key,) = [o.key for o in store.list("snapshots/")][:1]
    path = _object_file(tmp_path, key)
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(bytes(data))

    report = _verify(tmp_path, store)

    assert [c["key"] for c in report.corrupt] == [key]
    assert report.ok == 1
    assert key in corrupt_message(report)


def test_a_truncated_object_is_named(tmp_path: Path) -> None:
    _, store = _archived(tmp_path, "a")
    (key,) = [o.key for o in store.list("snapshots/")]
    path = _object_file(tmp_path, key)
    path.write_bytes(path.read_bytes()[:-20])

    report = _verify(tmp_path, store)

    assert [c["key"] for c in report.corrupt] == [key]


def test_a_source_edited_in_place_at_the_same_size_is_moved_not_corrupt(tmp_path: Path) -> None:
    home, store = _archived(tmp_path, "a")
    transcript = next(home.rglob("a.jsonl"))
    raw = transcript.read_bytes()
    transcript.write_bytes(raw[:-2] + b"x\n")  # same size, other bytes

    report = _verify(tmp_path, store, home)

    assert (report.ok, report.corrupt, report.source_moved, report.compared_to_source) == (1, [], 1, 0)


def test_a_grown_source_is_not_a_difference(tmp_path: Path) -> None:
    home, store = _archived(tmp_path, "a")
    with next(home.rglob("a.jsonl")).open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","n":9}\n')

    report = _verify(tmp_path, store, home)

    assert (report.ok, report.compared_to_source, report.corrupt) == (1, 0, [])


def test_an_empty_store_has_nothing_to_check(tmp_path: Path) -> None:
    report = _verify(tmp_path, LocalStore(tmp_path / "store"))

    assert (report.in_store, report.sampled, report.corrupt) == (0, 0, [])


@pytest.mark.parametrize("n", [1, 12])
def test_the_message_caps_how_many_it_names(n: int) -> None:
    from a2kay.packs.agent_sessions.verify import VerifyReport  # noqa: PLC0415

    report = VerifyReport(sampled=20, corrupt=[{"key": f"snapshots/{i}.tar.zst", "reason": "x"} for i in range(n)])

    assert (f"and {n - 10} more" in corrupt_message(report)) == (n > 10)
