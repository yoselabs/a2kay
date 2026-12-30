from __future__ import annotations

import contextlib
import json
import os
import time
from typing import TYPE_CHECKING

from a2kay.bundled_jobs import adopt_inbox
from a2kay.jobsdk.ctx import JobContext
from a2kay.routers.graph import GraphRouter
from a2kay.services.audit.middleware import AuditEmitter
from a2kay.services.audit.store import AuditStore
from a2kay.services.validation import ValidationService
from a2kay.vaultfiles.attachments import _MAX_ATTACHMENT_BYTES
from a2kay_migrations.retire_asks import retire_asks
from tests._helpers import as_str, maps
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from a2kay.routers.entity import EntityRouter
    from a2kay.wire.models import EntityRead
    from tests.conftest import Vault


def _results(out: dict[str, object]) -> list[dict[str, object]]:
    return maps(out["results"])


_SETTLED = 3600


class _World:
    def __init__(self, ctx: JobContext, vault: Path, inbox: Path, audit: AuditStore, *, router: EntityRouter, v: Vault) -> None:
        self.v = v
        self.ctx = ctx
        self.vault = vault
        self.inbox = inbox
        self.audit = audit
        self.router = router

    def router_create_project(self) -> None:
        from tests._helpers import run  # noqa: PLC0415

        run(self.router.create(type_="project", id_="7", title="Acme", body="Notes.\n"))

    def sweep(self) -> dict[str, object]:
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


def _world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, inbox: str | None = "inbox") -> _World:
    v = build_vault(tmp_path, plugin="kernel")
    layout, ontology, graph = v.layout, v.ontology, v.graph
    audit = AuditStore.open(layout.audit_log)
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = v.entity_router()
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
    return _World(ctx, layout.vault_root, inbox_dir or tmp_path / "absent", audit, router=router, v=v)


def test_unset_inbox_is_a_clean_no_op(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch, inbox=None)
    assert w.sweep() == {"adopted": 0, "skipped": "no inbox configured"}


def test_missing_inbox_directory_is_a_clean_no_op(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    monkeypatch.setenv("A2KAY_INBOX_DIR", str(tmp_path / "does-not-exist"))
    assert w.sweep() == {"adopted": 0, "skipped": "no inbox configured"}


def test_partial_transfers_and_placeholders_are_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    for name in (".DS_Store", "~$deck.pptx", "report.pdf.part", "a.tmp", "b.crdownload", "c.download", "report.pdf.icloud"):
        w.drop(name, b"x")
    out = w.sweep()
    assert out["adopted"] == 0
    assert w.adopted() == []
    reasons = {r["reason"] for r in _results(out)}
    assert reasons <= {"hidden_or_lock_file", "partial_or_placeholder"}


def test_the_queue_folders_are_not_swept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("Imported/old.png", b"PNG")
    w.drop("Failed/old.sh", b"x")
    assert _results(w.sweep()) == []


def test_an_unsettled_file_waits_for_a_later_sweep(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    fresh = w.drop("scan.png", b"PNG", age_seconds=0)
    out = w.sweep()
    assert out["adopted"] == 0
    assert [r["reason"] for r in _results(out)] == ["not_settled"]

    old = time.time() - _SETTLED
    os.utime(fresh, (old, old))
    assert w.sweep()["adopted"] == 1


def test_oversized_and_disallowed_files_move_to_failed_with_their_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert {r["name"]: r["reason"] for r in _results(out)} == {
        "evil.sh": "type_not_allowed",
        "huge.png": "too_large",
    }
    assert sorted(p.name for p in (w.inbox / "Failed").iterdir()) == ["evil.sh", "evil.sh.reason.txt", "huge.png", "huge.png.reason.txt"]
    assert "type_not_allowed" in (w.inbox / "Failed" / "evil.sh.reason.txt").read_text(encoding="utf-8")
    assert [p.name for p in w.inbox.iterdir()] == ["Failed"]
    assert _results(w.sweep()) == [], "a failed file is not swept again"


def test_a_zero_byte_stub_waits_where_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    stub = w.drop("scan.png", b"")
    out = w.sweep()
    assert [r["reason"] for r in _results(out)] == ["zero_byte"]
    assert stub.is_file()


def test_adoption_quarantines_the_file_and_touches_nothing_else(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    src = w.drop("KDL-panel.pdf", b"%PDF-1.4 panel")

    out = w.sweep()
    assert out["adopted"] == 1

    files = w.adopted()
    assert len(files) == 1
    (inbox,) = _inbox_items(w)
    fields = inbox.fields
    assert (fields["status"], fields["subtype"], fields["source"]) == ("new", "file", "drop"), "an adopted file waits in the inbox"
    assert inbox.title == "KDL-panel.pdf"
    assert fields["origin_path"] == str(src)
    sha = as_str(fields["sha256"])
    assert sha
    assert len(sha) == 64
    assert fields["arrived_at"]

    assert [a.name for a in inbox.meta.attachments] == ["KDL-panel.pdf"]
    assert w.ctx.attachment(ref=inbox.ref, name="KDL-panel.pdf").bytes == b"%PDF-1.4 panel"

    all_entities = sorted(p for p in w.vault.rglob("*.md") if ".a2kay" not in p.parts)
    asks = sorted((w.vault / "Asks").glob("*.md"))
    assert all_entities == sorted([*files, *asks])
    assert len(asks) == 0
    schema = w.v.ontology.schemas["inbox"]
    assert schema.time == "arrived_at"
    assert schema.ui is not None
    assert schema.ui.queue is not None
    assert (schema.ui.queue.status, schema.ui.queue.waiting) == ("status", "open")


def test_adoption_is_audited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"PNG")
    w.sweep()
    verbs = [r.verb for r in w.audit.query()]
    assert "entity.create" in verbs, f"adoption left no audit trail: {verbs}"


def test_a_taken_file_moves_to_imported_and_is_never_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    src = w.drop("scan.png", b"PNG")
    out = w.sweep()
    assert not src.exists()
    assert (w.inbox / "Imported" / "scan.png").read_bytes() == b"PNG"
    assert _results(out)[0]["moved_to"] == "Imported/scan.png"


def test_a_file_is_moved_only_after_its_item_is_committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    src = w.drop("scan.png", b"PNG")

    def refuse(**_: object) -> None:
        msg = "the vault refused the item"
        raise RuntimeError(msg)

    monkeypatch.setattr(w.ctx, "create", refuse)
    with contextlib.suppress(RuntimeError):
        w.sweep()
    assert src.read_bytes() == b"PNG", "a file whose item was not created stays where the owner put it"
    assert not (w.inbox / "Imported").exists()


def test_re_running_the_sweep_adopts_nothing_new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"PNG")
    assert w.sweep()["adopted"] == 1

    second = w.sweep()
    assert second["adopted"] == 0
    assert second["results"] == [], "the taken file left the folder"
    assert len(w.adopted()) == 1


def test_a_sync_conflict_copy_is_deduplicated_by_content(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("report.pdf", b"%PDF-1.4 same")
    w.drop("report (1).pdf", b"%PDF-1.4 same")

    out = w.sweep()
    assert out["adopted"] == 1
    assert len(w.adopted()) == 1
    (item,) = _inbox_items(w)
    (dup,) = (r for r in _results(out) if not r["adopted"])
    assert (dup["reason"], dup["duplicate_of"]) == ("already_adopted", item.ref)
    assert sorted(p.name for p in (w.inbox / "Imported").iterdir()) == ["report (1).pdf", "report.pdf"]


def test_distinct_files_sharing_a_name_do_not_collide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    w.drop("scan.png", b"FIRST")
    assert w.sweep()["adopted"] == 1
    w.drop("scan.png", b"SECOND")
    assert w.sweep()["adopted"] == 1
    assert len(w.adopted()) == 2, "different bytes are different inbox items"
    assert sorted(p.name for p in (w.inbox / "Imported").iterdir()) == ["scan (2).png", "scan.png"], "a taken name is never overwritten"


def _inbox_items(w: _World) -> list[EntityRead]:
    return [w.ctx.read(ref=row.ref) for row in w.ctx.graph.query(type_="inbox").items]


def test_old_inbox_without_queue_still_asks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch)
    schema = w.v.ontology.get("inbox")
    old = schema.model_dump(mode="json", by_alias=True)
    old.pop("ui", None)
    (w.v.layout.ontology_dir / "inbox.yml").write_text(json.dumps(old))
    w.v.ontology.load()
    w.drop("receipt.txt", b"Fictional receipt")
    w.sweep()
    asks = w.ctx.graph.query(type_="ask").items
    assert len(asks) == 1
    assert asks[0].title == "What is receipt.txt?"
    report: list[str] = []
    retire_asks(w.v.layout, report.append, apply=True)
    assert any("run a2kay migrate first" in line for line in report)
    assert len(w.ctx.graph.query(type_="ask").items) == 1


def test_old_inbox_answer_is_applied_without_a_drop_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch, inbox=None)
    item = w.ctx.create(type_="inbox", title="Receipt", fields={"status": "new"})
    w.router_create_project()
    w.ctx.create(type_="ask", title="What is receipt?", fields={"asked_by": "adopt-inbox", "about": [item.ref], "answer": "[[project/7]]"})
    w.sweep()
    assert w.ctx.read(ref=item.ref).fields["status"] == "absorbed"
    assert not w.ctx.graph.query(type_="ask").items


def test_old_inbox_missing_target_clears_the_answer_for_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = _world(tmp_path, monkeypatch, inbox=None)
    item = w.ctx.create(type_="inbox", title="Receipt", fields={"status": "new"})
    ask = w.ctx.create(
        type_="ask",
        title="What is receipt?",
        fields={"asked_by": "adopt-inbox", "about": [item.ref], "answer": "[[project/missing]]"},
    )
    w.sweep()
    held = w.ctx.read(ref=ask.ref)
    assert not held.fields.get("answer")
    assert held.body == "Your answer could not be applied: the target is unavailable; answer the ask again.\n"
    w.sweep()
    assert w.ctx.read(ref=ask.ref).meta.version == held.meta.version
    assert w.ctx.read(ref=item.ref).fields["status"] == "new"
