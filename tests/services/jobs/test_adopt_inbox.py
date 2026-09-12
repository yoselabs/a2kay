"""The adopt-inbox sweep (attachment-inbox, design D5/D6).

Driven against a **real** `JobContext` over a real `EntityRouter`, not a fake ctx:
the whole point of the sweep is that it produces a genuine quarantined entity with
genuine attached bytes through the same `file_path` ingress a session uses, so a
fake `create` would test nothing that matters.

Every byte lands under `tmp_path`; `A2KAY_INBOX_DIR` and `A2KAY_VAULT` are set per
test via monkeypatch, never inherited from the developer's shell.
"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING, Any

from a2kay.bootstrap.install import install_bootstrap
from a2kay.bootstrap.jobs import adopt_inbox
from a2kay.core import frontmatter_io
from a2kay.core.audit_middleware import AuditEmitter
from a2kay.core.inbox import unlinked_inbox_files
from a2kay.core.layout import VaultLayout
from a2kay.routers._entity_attachments import _MAX_ATTACHMENT_BYTES
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.jobs.ctx import JobContext
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path

# Old enough to be settled without making the tests sleep.
_SETTLED = 3600


class _World:
    def __init__(self, ctx: JobContext, vault: Path, inbox: Path, audit: AuditStore, router: EntityRouter) -> None:
        self.ctx = ctx
        self.vault = vault
        self.inbox = inbox
        self.audit = audit
        self.router = router

    def sweep(self) -> dict[str, Any]:
        return adopt_inbox.run(self.ctx, {})

    def adopted(self) -> list[Path]:
        return sorted((self.vault / "Inbox" / "files").glob("*.md"))

    def drop(self, name: str, data: bytes, *, age_seconds: int = _SETTLED) -> Path:
        p = self.inbox / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        old = time.time() - age_seconds
        os.utime(p, (old, old))
        return p


def _world(tmp_path: Path, monkeypatch: Any, *, inbox: str | None = "inbox") -> _World:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="kernel")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    router.audit = AuditEmitter(store=audit, instance="kay-test")
    ctx = JobContext(entity_router=router, graph_router=object(), meta_router=object())  # type: ignore[arg-type]

    monkeypatch.setenv("A2KAY_VAULT", str(layout.vault_root))
    inbox_dir = tmp_path / inbox if inbox else None
    if inbox_dir is not None:
        inbox_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("A2KAY_INBOX_DIR", str(inbox_dir))
    else:
        monkeypatch.delenv("A2KAY_INBOX_DIR", raising=False)
    return _World(ctx, layout.vault_root, inbox_dir or tmp_path / "absent", audit, router)


# --- configuration is optional ----------------------------------------------


def test_unset_inbox_is_a_clean_no_op(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch, inbox=None)
    assert w.sweep() == {"adopted": 0, "skipped": "no inbox configured"}


def test_missing_inbox_directory_is_a_clean_no_op(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    monkeypatch.setenv("A2KAY_INBOX_DIR", str(tmp_path / "does-not-exist"))
    assert w.sweep() == {"adopted": 0, "skipped": "no inbox configured"}


# --- what is skipped ---------------------------------------------------------


def test_partial_transfers_and_placeholders_are_skipped(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    for name in (".DS_Store", "~$deck.pptx", "report.pdf.part", "a.tmp", "b.crdownload", "c.download", "report.pdf.icloud"):
        w.drop(name, b"x")
    out = w.sweep()
    assert out["adopted"] == 0
    assert w.adopted() == []
    reasons = {r["reason"] for r in out["results"]}
    assert reasons <= {"hidden_or_lock_file", "partial_or_placeholder"}


def test_an_unsettled_file_waits_for_a_later_sweep(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    fresh = w.drop("scan.png", b"PNG", age_seconds=0)
    out = w.sweep()
    assert out["adopted"] == 0
    assert [r["reason"] for r in out["results"]] == ["not_settled"]

    # Once it settles, the very same file is adopted.
    old = time.time() - _SETTLED
    os.utime(fresh, (old, old))
    assert w.sweep()["adopted"] == 1


def test_oversized_and_disallowed_files_are_skipped(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("evil.sh", b"#!/bin/sh")
    big = w.drop("huge.png", b"")
    with big.open("wb") as fh:
        fh.truncate(_MAX_ATTACHMENT_BYTES + 1)
    old = time.time() - _SETTLED
    os.utime(big, (old, old))

    out = w.sweep()
    assert out["adopted"] == 0
    assert w.adopted() == []
    assert {r["name"]: r["reason"] for r in out["results"]} == {
        "evil.sh": "type_not_allowed",
        "huge.png": "too_large",
    }


# --- adoption ----------------------------------------------------------------


def test_adoption_quarantines_the_file_and_touches_nothing_else(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    src = w.drop("KDL-panel.pdf", b"%PDF-1.4 panel")

    out = w.sweep()
    assert out["adopted"] == 1

    files = w.adopted()
    assert len(files) == 1
    fm = _frontmatter(files[0])
    assert fm["status"] == "unlinked", "adopted files are quarantined, never live evidence"
    assert fm["title"] == "KDL-panel.pdf"
    assert fm["origin_path"] == str(src)
    assert fm["sha256"] and len(fm["sha256"]) == 64
    assert fm["adopted_at"]

    # The receipt contract crosses a boundary: the sweep WRITES `origin_path`, the triage
    # scan READS it (inbox-adoption-receipt). Pin the exact key here so a rename on either
    # side can't leave both unit halves green while the chain is broken.
    (entry,) = unlinked_inbox_files(w.vault)
    assert entry.origin_path == str(src)

    # The bytes rode in as the entity's attachment.
    stored = files[0].parent / f"{files[0].stem}.attachments" / "KDL-panel.pdf"
    assert stored.read_bytes() == b"%PDF-1.4 panel"
    assert [a["name"] for a in fm["attachments"]] == ["KDL-panel.pdf"]

    # Nothing else in the vault was created or modified: the only entity is the
    # inbox file itself. Auto-linking is the wrong-link hazard the design forbids.
    all_entities = [p for p in w.vault.rglob("*.md") if ".a2kay" not in p.parts]
    assert all_entities == files


def test_adoption_is_audited(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"PNG")
    w.sweep()
    verbs = [r.verb for r in w.audit.query()]
    assert "entity.create" in verbs, f"adoption left no audit trail: {verbs}"


def test_the_source_file_is_never_consumed(tmp_path: Path, monkeypatch: Any) -> None:
    """The drop folder is synced — deleting there propagates to the user's phone."""
    w = _world(tmp_path, monkeypatch)
    src = w.drop("scan.png", b"PNG")
    w.sweep()
    assert src.is_file()
    assert src.read_bytes() == b"PNG"


# --- dedup -------------------------------------------------------------------


def test_re_running_the_sweep_adopts_nothing_new(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"PNG")
    assert w.sweep()["adopted"] == 1

    second = w.sweep()
    assert second["adopted"] == 0
    assert [r["reason"] for r in second["results"]] == ["already_adopted"]
    assert len(w.adopted()) == 1


def test_a_sync_conflict_copy_is_deduplicated_by_content(tmp_path: Path, monkeypatch: Any) -> None:
    """`report (1).pdf` beside `report.pdf` is certain in a synced folder."""
    w = _world(tmp_path, monkeypatch)
    w.drop("report.pdf", b"%PDF-1.4 same")
    w.drop("report (1).pdf", b"%PDF-1.4 same")

    out = w.sweep()
    assert out["adopted"] == 1
    assert len(w.adopted()) == 1
    assert sorted(r["reason"] for r in out["results"] if not r["adopted"]) == ["already_adopted"]


def test_distinct_files_sharing_a_name_do_not_collide(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"FIRST")
    assert w.sweep()["adopted"] == 1
    w.drop("scan.png", b"SECOND")  # same name, replaced content
    assert w.sweep()["adopted"] == 1
    assert len(w.adopted()) == 2, "the slug carries the digest, so different bytes get different entities"


def _frontmatter(path: Path) -> dict[str, Any]:
    return frontmatter_io.read(path).frontmatter
