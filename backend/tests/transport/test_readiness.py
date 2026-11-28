"""What a starting server says it waits for: the one rule of precedence between a refusal,
a blocker, the running stage and ready (ADR 0066)."""

from __future__ import annotations

import contextlib

import pytest

from a2kay.transport.readiness import Readiness, Stage

_LOCK = Stage("conflict_lock", "conflict lock on 1 file(s)", files=("Projects/8/README.md",))


def _refused(r: Readiness) -> None:
    r.refuse("the vault is in format 99")


def _blocked_while_indexing(r: Readiness) -> None:
    _ = r.add_blocker(lambda: _LOCK)
    with r.stage("indexing", "building the search index"):
        r.progress(1, 3)
        assert r.current() == _LOCK


def _blocked_after_ready(r: Readiness) -> None:
    _ = r.add_blocker(lambda: _LOCK)
    r.ready()


def _blocker_removed(r: Readiness) -> None:
    remove = r.add_blocker(lambda: _LOCK)
    r.ready()
    remove()


def _blocker_lifted(r: Readiness) -> None:
    _ = r.add_blocker(lambda: None)
    r.ready()


def _indexing(r: Readiness) -> None:
    with r.stage("opening", "opening the vault"):
        pass
    # Left running: the stage has not ended when the server is asked.
    contextlib.ExitStack().enter_context(r.stage("indexing", "building the search index"))
    r.progress(2, 5)


def _between_stages(r: Readiness) -> None:
    with r.stage("opening", "opening the vault"):
        pass


@pytest.mark.parametrize(
    ("act", "stage", "body"),
    [
        (lambda _r: None, "starting", {"stage": "starting", "message": "the server is starting"}),
        (_refused, "refused", {"stage": "refused", "message": "the vault is in format 99"}),
        (_blocked_while_indexing, "conflict_lock", {"files": ["Projects/8/README.md"]}),
        (_blocked_after_ready, "conflict_lock", {"stage": "conflict_lock"}),
        (_blocker_removed, "ready", {"stage": "ready"}),
        (_blocker_lifted, "ready", {"stage": "ready"}),
        (_indexing, "indexing", {"message": "building the search index", "progress": {"done": 2, "total": 5}}),
        # Between two stages the boot has not finished: not ready.
        (_between_stages, "starting", {"stage": "starting"}),
    ],
    ids=["fresh", "refused", "blocker-over-stage", "blocker-over-ready", "blocker-removed", "blocker-lifted", "progress", "between-stages"],
)
def test_current_names_what_the_server_waits_for(act: object, stage: str, body: dict[str, object]) -> None:
    readiness = Readiness()
    assert callable(act)
    act(readiness)
    current = readiness.current()
    assert current.name == stage
    assert body.items() <= current.to_json().items()


def test_listeners_hear_each_stage_in_order_until_they_unsubscribe() -> None:
    readiness = Readiness()
    heard: list[tuple[str, str]] = []
    unsubscribe = readiness.subscribe(lambda event, stage: heard.append((event, stage.name)))
    with readiness.stage("indexing", "building the search index"):
        readiness.progress(1, 1)
    readiness.ready()
    unsubscribe()
    readiness.refuse("late")
    assert heard == [("start", "indexing"), ("progress", "indexing"), ("end", "indexing"), ("ready", "ready")]
