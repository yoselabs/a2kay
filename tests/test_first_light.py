"""First-light integration — end-to-end through the fully-wired build_components.

These exercise the real constructor-injection wiring (all six routers + GraphStore +
AuditStore + the @audited emitter) against a throwaway vault, complementing the
read-only real-vault check in test_real_vault.py.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.document import Document
from a2kay.core.typed_errors import VersionConflictError
from tests._helpers import run
from tests._vault import init_and_build


def _routers(tmp_path: Path) -> tuple[dict, Path]:
    vault = tmp_path / "vault"
    c = init_and_build("kay-test", vault_root=vault, config_root=tmp_path / "config", pack="k")
    routers = {router.slug: router for router in c.routers}
    return routers, vault


def test_create_adr_backlinks_and_audits(tmp_path: Path) -> None:
    routers, _ = _routers(tmp_path)
    entity, admin = routers["entity"], routers["admin"]

    proj = run(entity.create(type_="project", id_="136", title="a2kay"))
    assert proj.emitted == []  # ontology-v2: a project emits no companion

    run(entity.create(type_="decision", id_="0014", parent="project/136", title="Example"))
    # The ADR is contained_in the project: a child is counted, not listed (05 §4.2).
    proj_read = run(entity.read(ref="project/136"))
    assert proj_read.link_counts == {"in:decision:contained_in": 1}

    # Audit log recorded the writes.
    rows = run(admin.audit_log())
    verbs = {r["verb"] for r in rows}
    assert "entity.create" in verbs


def test_a_stale_version_is_refused_with_the_current_entity(tmp_path: Path) -> None:
    routers, vault = _routers(tmp_path)
    entity = routers["entity"]
    run(entity.create(type_="project", id_="1", title="P"))
    read = run(entity.read(ref="project/1"))

    # Simulate an external (Obsidian) edit landing after our read.
    readme = vault / "Projects" / "001-p" / "README.md"
    doc = frontmatter_io.read(readme)
    frontmatter_io.write(readme, Document(frontmatter={**doc.frontmatter, "status": "edited-elsewhere"}, body=doc.body))
    canonical_before = readme.read_text(encoding="utf-8")

    with pytest.raises(VersionConflictError) as exc:
        run(entity.update(ref="project/1", body="my version\n", version=read.meta.version))

    # Canonical preserved, nothing parked beside it; the refusal carries what is there now.
    assert readme.read_text(encoding="utf-8") == canonical_before
    assert not list((vault / "Projects" / "001-p").glob("README.conflict.*.md"))
    # ...in the read shape (mcp-wire-v2): fields and meta, as `read` returns them.
    current = exc.value.details["current"]
    assert current["ref"] == "project/1"
    assert current["fields"]["status"] == "edited-elsewhere"
    assert current["meta"]["version"] != read.meta.version


def test_readme_documents_second_instance_onboarding() -> None:
    # 17.6: README mentions the multi-instance story (kay-alt onboarding).
    readme = Path(__file__).resolve().parents[1] / "README.md"
    text = readme.read_text(encoding="utf-8").lower()
    assert "multi-instance" in text or "kay-alt" in text or "instance" in text
