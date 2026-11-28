"""A log the server holds open is bounded while it runs (owner/log_rotation.py, a2kay-x7xr)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.owner.log_rotation import trim_in_place

if TYPE_CHECKING:
    from pathlib import Path


def test_a_log_over_its_cap_rolls_to_dot_one_and_the_writer_goes_on_in_the_same_file(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    with log.open("a", encoding="utf-8") as writer:  # one append-mode handle that outlives the trim, as the server's is
        writer.write("a" * 100 + "\n")
        writer.flush()
        assert trim_in_place(log, max_bytes=50, keep=2) is True
        writer.write("after\n")
    assert (tmp_path / "daemon.log.1").read_text() == "a" * 100 + "\n"
    assert log.read_text() == "after\n"


@pytest.mark.parametrize("size", [0, 50])
def test_a_log_within_its_cap_is_left_alone(tmp_path: Path, size: int) -> None:
    log = tmp_path / "daemon.log"
    log.write_text("x" * size)
    assert trim_in_place(log, max_bytes=50, keep=2) is False
    assert log.read_text() == "x" * size
    assert not (tmp_path / "daemon.log.1").exists()


def test_a_missing_log_is_no_error(tmp_path: Path) -> None:
    assert trim_in_place(tmp_path / "gone.log", max_bytes=50, keep=2) is False


def test_the_oldest_roll_is_dropped_past_keep(tmp_path: Path) -> None:
    log = tmp_path / "daemon.log"
    for round_ in ("one", "two", "three"):
        log.write_text(round_ * 30)
        assert trim_in_place(log, max_bytes=50, keep=2) is True
    assert (tmp_path / "daemon.log.1").read_text() == "three" * 30
    assert (tmp_path / "daemon.log.2").read_text() == "two" * 30
    assert not (tmp_path / "daemon.log.3").exists()
