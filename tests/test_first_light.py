"""First-light integration — end-to-end through the fully-wired build_app.

These exercise the real DI wiring (all four routers + GraphStore + AuditStore +
the @audited emitter) against a throwaway vault, complementing the read-only
real-vault check in test_real_vault.py.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import a2kit
import pytest
from openpyxl import Workbook

from a2kay.app import build_app
from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import VersionConflictError


def _routers(tmp_path: Path) -> tuple[dict, Path]:
    vault = tmp_path / "vault"
    app: a2kit.App = build_app("kay-test", vault_root=vault, config_root=tmp_path / "config")
    routers = {t.router.slug: t.router for t in app.tools()}
    return routers, vault


def _run(coro):
    return asyncio.run(coro)


def test_create_adr_emits_timeline_and_audits(tmp_path: Path) -> None:
    routers, _ = _routers(tmp_path)
    entity, admin = routers["entity"], routers["admin"]

    proj = _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    assert any("timeline.md" in e for e in proj.emitted)  # 17.3 timeline emit

    _run(entity.create(entity_type="adr", id="0014", slug="example", parent="136", frontmatter={"title": "Example", "parent": "136"}))
    # Backlinks: the ADR is contained_in the project.
    proj_read = _run(entity.read(entity_type="project", id="136"))
    assert any("adr" in b for b in proj_read.backlinks)

    # Audit log recorded the writes.
    rows = _run(admin.audit_log())
    verbs = {r["verb"] for r in rows}
    assert "entity.create" in verbs


def test_upload_xlsx_path_mode_retains_binary(tmp_path: Path) -> None:
    routers, vault = _routers(tmp_path)
    entity = routers["entity"]
    _run(entity.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))

    wb = Workbook()
    ws = wb.active
    ws.append(["k", "v"])
    ws.append(["alpha", 1])
    src = tmp_path / "estimate.xlsx"
    wb.save(src)

    out = _run(entity.upload(parent_type="project", parent_id="136", attachment_role="source", path=str(src)))
    assert out.fidelity in {"high", "partial", "failed"}
    # Binary retained in the vault; original left in place.
    assert (vault / "Projects" / "136-a2kay" / "raw" / "estimate.xlsx").exists()
    assert src.exists()


def test_stale_if_version_writes_conflict_file(tmp_path: Path) -> None:
    routers, vault = _routers(tmp_path)
    entity = routers["entity"]
    _run(entity.create(entity_type="project", id="1", slug="p", frontmatter={"title": "X"}))
    read = _run(entity.read(entity_type="project", id="1"))

    # Simulate an external (Obsidian) edit landing after our read.
    readme = vault / "Projects" / "1-p" / "README.md"
    doc = frontmatter_io.read(readme)
    frontmatter_io.write(readme, Document(frontmatter={**doc.frontmatter, "status": "edited-elsewhere"}, body=doc.body))
    canonical_before = readme.read_text(encoding="utf-8")

    with pytest.raises(VersionConflictError):
        _run(entity.update(entity_type="project", id="1", body="my version\n", if_version=read.version))

    # Canonical preserved; a conflict file sits beside it.
    assert readme.read_text(encoding="utf-8") == canonical_before
    conflicts = list((vault / "Projects" / "1-p").glob("README.conflict.*.md"))
    assert conflicts, "expected a conflict file"


def test_readme_documents_second_instance_onboarding() -> None:
    # 17.6: README mentions the multi-instance story (kay-alt onboarding).
    readme = Path(__file__).resolve().parents[1] / "README.md"
    text = readme.read_text(encoding="utf-8").lower()
    assert "multi-instance" in text or "kay-alt" in text or "instance" in text
