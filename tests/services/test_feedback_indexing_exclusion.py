"""Feedback files are indexer-skipped (feedback-loop).

`.a2kay/feedback/*.md` must be excluded from the graph index and the search index —
the same class of exclusion applied to `*.distilled.md` overlays and the rest of
`.a2kay/`. This locks the invariant that a feedback write never surfaces as knowledge
and that the sink location keeps it out of every derived index.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.services.feedback_store import FeedbackStore
from a2kay.services.graph_indexer import iter_indexable
from a2kay.services.watcher import _is_entity_md

if TYPE_CHECKING:
    from pathlib import Path


def _write_one(tmp_path: Path) -> tuple[VaultLayout, Path]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", config_root=tmp_path / "config")
    store = FeedbackStore(layout=layout, audit=None, clock=lambda: datetime(2026, 7, 22, tzinfo=UTC))
    rec = store.write(situation="s", friction="f", instance="kay-test", a2kay_version="0.1.0")
    return layout, layout.vault_root / rec.path


def test_feedback_file_is_not_in_the_indexable_set(tmp_path: Path) -> None:
    layout, feedback_file = _write_one(tmp_path)
    assert feedback_file.exists()
    indexable = set(iter_indexable(layout.vault_root))
    assert feedback_file not in indexable
    # And nothing under .a2kay/feedback/ leaks in.
    assert not any(".a2kay" in p.parts and "feedback" in p.parts for p in indexable)


def test_a_real_entity_alongside_feedback_still_indexes(tmp_path: Path) -> None:
    layout, feedback_file = _write_one(tmp_path)
    entity = layout.vault_root / "Projects" / "p1.md"
    entity.parent.mkdir(parents=True, exist_ok=True)
    entity.write_text("---\ntype: project\nid: p1\n---\nbody\n", encoding="utf-8")
    indexable = set(iter_indexable(layout.vault_root))
    assert entity in indexable  # the exclusion is scoped to .a2kay/, not the whole vault
    assert feedback_file not in indexable


def test_watcher_filter_ignores_feedback_writes(tmp_path: Path) -> None:
    # The FS watcher must not treat a feedback write as an out-of-band entity edit
    # (which would run reconcile and publish a ChangeEvent).
    _layout, feedback_file = _write_one(tmp_path)
    assert _is_entity_md(None, str(feedback_file)) is False  # type: ignore[arg-type]
