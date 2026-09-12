"""MetaRouter.feedback — the in-band friction write verb (feedback-loop).

An agent calls `meta.feedback(...)` the moment a verb/response is unhandy; it persists
one indexer-skipped markdown report and records one `meta.feedback` audit row.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.core.audit_middleware import AuditEmitter
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.meta import MetaRouter
from a2kay.routers.responses import FeedbackResult
from a2kay.services.audit_store import AuditStore
from a2kay.services.feedback_store import FeedbackStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[MetaRouter, VaultLayout, AuditStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    feedback = FeedbackStore(layout=layout, audit=audit)
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard(), feedback=feedback)
    meta.audit = AuditEmitter(store=audit, instance="kay-test")
    return meta, layout, audit


def _run(coro):  # type: ignore[no-untyped-def]
    return asyncio.run(coro)


def test_feedback_persists_one_record_and_one_audit_row(tmp_path: Path) -> None:
    meta, layout, audit = _setup(tmp_path)

    out = _run(
        meta.feedback(
            situation="linking two notes",
            friction="the verb wanted full paths, not ids",
            suggestion="accept bare ids",
        )
    )

    assert isinstance(out, FeedbackResult)
    files = list(layout.feedback_dir.glob("*.md"))
    assert len(files) == 1
    assert out.path == str(files[0].relative_to(layout.vault_root))
    rows = audit.query(verb="meta.feedback")
    assert len(rows) == 1
    assert rows[0].verb == "meta.feedback"


def test_minimal_call_defaults_kind_ux_and_omits_suggestion(tmp_path: Path) -> None:
    meta, layout, _audit = _setup(tmp_path)

    out = _run(meta.feedback(situation="s", friction="f"))

    assert out.kind == "ux"
    assert out.source_tool == "a2kay"
    text = (layout.vault_root / out.path).read_text(encoding="utf-8")
    assert "suggestion:" not in text


def test_feedback_is_a_write_verb_on_the_meta_router(tmp_path: Path) -> None:
    _setup(tmp_path)
    assert MetaRouter.feedback in MetaRouter.tools
