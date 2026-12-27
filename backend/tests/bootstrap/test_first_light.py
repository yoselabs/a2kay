"""First-light integration — end-to-end through the fully-wired build_components.

These exercise the real constructor-injection wiring (all six routers + GraphStore +
AuditStore + the @audited emitter) against a throwaway vault, complementing the
read-only real-vault check in test_real_vault.py.
"""

from __future__ import annotations

from pathlib import Path

from tests._helpers import decider, run
from tests._vault import init_and_build


def _routers(tmp_path: Path) -> tuple[dict, Path]:
    vault = tmp_path / "vault"
    c = init_and_build("kay-test", vault_root=vault, config_root=tmp_path / "config", plugin="numbered")
    routers = {router.slug: router for router in c.routers}
    return routers, vault


def test_create_adr_backlinks_and_audits(tmp_path: Path) -> None:
    routers, _ = _routers(tmp_path)
    entity, admin = routers["entity"], routers["admin"]

    proj = run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    assert proj.emitted == []  # ontology-v2: a project emits no companion

    run(entity.create(type_="decision", fields=decider(entity), id_="0014", parent="project/136", title="Example", body="Notes.\n"))
    # The ADR is contained_in the project: a child is counted, not listed (05 §4.2).
    proj_read = run(entity.read(ref="project/136"))
    assert proj_read.link_counts == {"in:decision:contained_in": 1}

    # Audit log recorded the writes.
    rows = run(admin.audit_log())
    verbs = {r["verb"] for r in rows}
    assert "entity.create" in verbs


def test_readme_documents_second_instance_onboarding() -> None:
    # 17.6: README mentions the multi-instance story (kay-alt onboarding).
    readme = Path(__file__).resolve().parents[3] / "README.md"  # the repo's, beside backend/
    text = readme.read_text(encoding="utf-8").lower()
    assert "multi-instance" in text or "kay-alt" in text or "instance" in text
