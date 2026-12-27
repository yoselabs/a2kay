"""MetaRouter.feedback — the in-band friction write verb (feedback-loop).

An agent calls `meta.feedback(...)` the moment a verb/response is unhandy; it persists
one indexer-skipped markdown report and records one `meta.feedback` audit row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.vault.layout import VaultLayout
from a2kay.core.writes.write_scope import WriteScope
from a2kay.routers.meta import MetaRouter
from a2kay.services.audit.feedback_store import FeedbackStore
from a2kay.services.audit.middleware import AuditEmitter
from a2kay.services.audit.store import AuditStore
from a2kay.services.graph.store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[MetaRouter, VaultLayout, AuditStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_log)
    feedback = FeedbackStore(layout=layout, audit=audit)
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_scope=WriteScope(), feedback=feedback)
    meta.audit = AuditEmitter(store=audit, instance="kay-test")
    return meta, layout, audit


def test_feedback_is_a_write_verb_on_the_meta_router(tmp_path: Path) -> None:
    _setup(tmp_path)
    assert "meta_feedback" in {v.name for v in verbs_of(MetaRouter) if not v.read_only}
