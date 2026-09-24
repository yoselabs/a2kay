"""AdminRouter.feedback_list — CLI-only retrieval of the feedback loop (feedback-loop).

Rung 1: list the `.a2kay/feedback/` folder, filtered, most-recent first. It must be
off the agent MCP surface (agents write feedback, operators read it).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.admin import AdminRouter
from a2kay.services.audit_middleware import AuditEmitter
from a2kay.services.audit_store import AuditStore
from a2kay.services.feedback_store import FeedbackStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.verb_derivation import derive_descriptors
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[AdminRouter, FeedbackStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit)
    admin.audit = AuditEmitter(store=audit, instance="kay-test")
    return admin, FeedbackStore(layout=layout, audit=None)


def test_feedback_list_filters_by_kind_most_recent_first(tmp_path: Path) -> None:
    admin, store = _setup(tmp_path)
    base = datetime(2026, 7, 22, 14, 0, 0, tzinfo=UTC)
    store._clock = lambda: base  # advance the injected clock between writes
    store.write(situation="older ux", friction="f", kind="ux", instance="kay-test", a2kay_version="0.1.0")
    store._clock = lambda: base + timedelta(minutes=1)
    store.write(situation="a bug", friction="f", kind="bug", instance="kay-test", a2kay_version="0.1.0")
    store._clock = lambda: base + timedelta(minutes=2)
    store.write(situation="newer ux", friction="f", kind="ux", instance="kay-test", a2kay_version="0.1.0")

    rows = run(admin.feedback_list(kind="ux"))
    assert [r["situation"] for r in rows] == ["newer ux", "older ux"]
    assert all(r["kind"] == "ux" for r in rows)
    assert rows[0]["path"].startswith(".a2kay/feedback/")


def test_feedback_list_is_cli_only_off_the_mcp_surface(tmp_path: Path) -> None:
    admin, _store = _setup(tmp_path)
    descriptors = {d.name: d for d in derive_descriptors(admin)}
    tool = descriptors["admin_feedback_list"]
    # `expose` lists only remote surfaces (cli is stripped); CLI-only ⇒ empty, so it is
    # off both the agent MCP surface and the internal HTTP api.
    assert "mcp" not in tool.expose
    assert tool.expose == ()


def test_a_malformed_since_is_an_input_error_not_a_bug(tmp_path: Path) -> None:
    """`datetime.fromisoformat` was called unguarded on caller text (a2kay-z4c).

    A bare `ValueError` reaches the wire as `kind="bug"` — a 500 for a mistyped
    timestamp, with nothing telling the caller what shape was wanted.
    """
    admin, _store = _setup(tmp_path)
    with pytest.raises(ValidationError) as exc:
        run(admin.feedback_list(since="last tuesday"))
    assert exc.value.kind == "input"
    assert exc.value.details["reason"] == "bad_since"
    assert "ISO 8601" in str(exc.value)


def test_an_absent_since_still_means_no_filter(tmp_path: Path) -> None:
    """The refusal must not have turned "unset" into an error — it is one notion of
    absence, and `None` is the one that means everything."""
    admin, store = _setup(tmp_path)
    store.write(situation="s", friction="f", kind="ux", instance="kay-test", a2kay_version="0.1.0")
    assert len(run(admin.feedback_list())) == 1
    assert len(run(admin.feedback_list(since=""))) == 1


def test_a_well_formed_since_filters(tmp_path: Path) -> None:
    admin, store = _setup(tmp_path)
    base = datetime(2026, 7, 22, 14, 0, 0, tzinfo=UTC)
    store._clock = lambda: base
    store.write(situation="old", friction="f", kind="ux", instance="kay-test", a2kay_version="0.1.0")
    store._clock = lambda: base + timedelta(days=2)
    store.write(situation="new", friction="f", kind="ux", instance="kay-test", a2kay_version="0.1.0")

    rows = run(admin.feedback_list(since=(base + timedelta(days=1)).isoformat()))
    assert [r["situation"] for r in rows] == ["new"]
