"""The adopt-inbox sweep (attachment-inbox, design D5/D6).

Driven against a **real** `JobContext` over a real `EntityRouter`, not a fake ctx:
the whole point of the sweep is that it produces a genuine quarantined entity with
genuine attached bytes through the same `attach` ingress a session uses, so a
fake `create` would test nothing that matters.

Every byte lands under `tmp_path`; `A2KAY_INBOX_DIR` and `A2KAY_VAULT` are set per
test via monkeypatch, never inherited from the developer's shell.
"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING, Any

from a2kay.bootstrap.jobs import adopt_inbox
from a2kay.jobsdk.ctx import JobContext
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.audit_middleware import AuditEmitter
from a2kay.services.audit_store import AuditStore
from a2kay.services.files.attachments import _MAX_ATTACHMENT_BYTES
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import EntityRead
    from tests.conftest import Vault

# Old enough to be settled without making the tests sleep.
_SETTLED = 3600


class _World:
    def __init__(self, ctx: JobContext, vault: Path, inbox: Path, audit: AuditStore, router: EntityRouter, v: Vault) -> None:
        self.v = v
        self.ctx = ctx
        self.vault = vault
        self.inbox = inbox
        self.audit = audit
        self.router = router

    def router_create_project(self) -> None:
        from tests._helpers import run  # noqa: PLC0415

        run(self.router.create(type_="project", id_="7", title="Acme"))

    def sweep(self) -> dict[str, Any]:
        return adopt_inbox.run(self.ctx, {})

    def adopted(self) -> list[Path]:
        return sorted((self.vault / "Inbox").glob("*.md"))

    def drop(self, name: str, data: bytes, *, age_seconds: int = _SETTLED) -> Path:
        p = self.inbox / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        old = time.time() - age_seconds
        os.utime(p, (old, old))
        return p


def _world(tmp_path: Path, monkeypatch: Any, *, inbox: str | None = "inbox") -> _World:
    v = build_vault(tmp_path, pack="kernel")
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    router.audit = AuditEmitter(store=audit, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    ctx = JobContext(entity_router=router, graph_router=graph_router, meta_router=object())  # type: ignore[arg-type]

    monkeypatch.setenv("A2KAY_VAULT", str(layout.vault_root))
    inbox_dir = tmp_path / inbox if inbox else None
    if inbox_dir is not None:
        inbox_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("A2KAY_INBOX_DIR", str(inbox_dir))
    else:
        monkeypatch.delenv("A2KAY_INBOX_DIR", raising=False)
    return _World(ctx, layout.vault_root, inbox_dir or tmp_path / "absent", audit, router, v)


# --- configuration is optional ----------------------------------------------


def test_unset_inbox_is_a_clean_no_op(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch, inbox=None)
    assert w.sweep() == {"adopted": 0, "applied": 0, "skipped": "no inbox configured"}


def test_missing_inbox_directory_is_a_clean_no_op(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    monkeypatch.setenv("A2KAY_INBOX_DIR", str(tmp_path / "does-not-exist"))
    assert w.sweep() == {"adopted": 0, "applied": 0, "skipped": "no inbox configured"}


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
    (capture,) = _captures(w)
    fields = capture.fields
    assert (fields["status"], fields["subtype"], fields["source"]) == ("new", "file", "drop"), "an adopted file waits in the inbox"
    assert capture.title == "KDL-panel.pdf"
    assert fields["origin_path"] == str(src)
    assert fields["sha256"] and len(fields["sha256"]) == 64
    assert fields["arrived_at"]

    # The bytes rode in as the entity's attachment.
    assert [a.name for a in capture.meta.attachments] == ["KDL-panel.pdf"]
    assert w.ctx.attachment(ref=capture.ref, name="KDL-panel.pdf").bytes == b"%PDF-1.4 panel"

    # Nothing else in the vault was created or modified: the inbox file and the ask
    # about it. Auto-linking is the wrong-link hazard the design forbids.
    all_entities = sorted(p for p in w.vault.rglob("*.md") if ".a2kay" not in p.parts)
    asks = sorted((w.vault / "Asks").glob("*.md"))
    assert all_entities == sorted([*files, *asks])
    assert len(asks) == 1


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
    assert len(w.adopted()) == 2, "different bytes are different captures"


def _captures(w: _World) -> list[EntityRead]:
    return [w.ctx.read(ref=row.ref) for row in w.ctx.graph.query(type_="capture").items]


# --- the ask -------------------------------------------------------------------


def _the_ask(w: _World) -> EntityRead:
    (row,) = w.ctx.graph.query(type_="ask").items
    return w.ctx.read(ref=row.ref)


def test_an_adopted_file_asks_what_it_is(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.pdf", b"%PDF-1.4 scan")

    w.sweep()

    (capture,) = _captures(w)
    ask = _the_ask(w)
    assert ask.title == "What is scan.pdf?"
    assert ask.fields["asked_by"] == "adopt-inbox"
    assert ask.fields["about"] == [{"ref": capture.ref, "title": "scan.pdf"}]


def test_an_answer_with_a_link_absorbs_the_capture_and_the_ask_is_gone(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.router_create_project()
    w.drop("scan.pdf", b"%PDF-1.4 scan")
    w.sweep()
    ask = _the_ask(w)
    w.ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": "[[project/7]]"})

    out = w.sweep()

    (capture,) = _captures(w)
    assert out["applied"] == 1
    assert (capture.fields["status"], capture.fields["absorbed_into"]) == ("absorbed", {"ref": "project/7", "title": "Acme"})
    assert w.ctx.graph.query(type_="ask").items == []


def test_an_answer_linking_nothing_is_asked_again(tmp_path: Path, monkeypatch: Any) -> None:
    # write-values-fit-their-field: the capture's update refuses a link to no entity, so the
    # sweep puts the question back to the owner instead of failing on it every run.
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.pdf", b"%PDF-1.4 scan")
    w.sweep()
    ask = _the_ask(w)
    w.ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": "[[project/404]]"})

    out = w.sweep()

    (capture,) = _captures(w)
    assert out["applied"] == 0
    assert capture.fields["status"] == "new"
    asked = _the_ask(w)
    assert asked.ref == ask.ref
    assert "answer" not in asked.fields


def test_any_other_answer_leaves_the_capture_new(tmp_path: Path, monkeypatch: Any) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.pdf", b"%PDF-1.4 scan")
    w.sweep()
    ask = _the_ask(w)
    w.ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": "junk, ignore it"})

    w.sweep()

    (capture,) = _captures(w)
    assert capture.fields["status"] == "new"
    assert w.ctx.graph.query(type_="ask").items == []
