"""Converting a v1 vault to ontology v2 (ontology-v2-conversion).

A fictional vault holding one of each v1 kind and every edge case the survey of the real
vault found: a superseded decision naming no successor, a dateless signal, a proposed
decision with a link pointing at it, statements with only a link, with citations and with
evidence, a timeline with entries, a scoping doc whose slug an artifact already has, and a
purchase list with items.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.app import build_components, init_vault
from a2kay.core import frontmatter_io
from a2kay.services.migration import ontology_v2

if TYPE_CHECKING:
    from pathlib import Path

C = "created: '2026-07-01T10:00:00Z'\nupdated: '2026-07-01T10:00:00Z'\n"

FILES = {
    "Projects/007-acme/README.md": (
        "---\ntype: project\ntitle: Acme Rollout\nstatus: active\n" + C + "extra:\n  k_source: Projects/007-acme/README.md\n"
        "statements:\n"
        "  - content: Acme runs 12k devices\n    link: '[[company/3|Fabrikam]]'\n"
        "  - content: Prices doubled in 2025\n    citations: [vendor deck p.4]\n"
        "  - content: Robin wants SSO first\n    attributed_to: '[[person/1|Robin Vale]]'\n"
        "  - content: Budget approved\n    evidence: ['[[source/1|Board minutes]]']\n"
        "---\nAcme body.\n"
    ),
    "Projects/007-acme/timeline.md": "---\ntype: timeline\nid: acme\n" + C + "---\n# Timeline\n\n## \n\n- Created.\n",
    "Researches/002-sso/readme.md": "---\ntype: research\ntitle: SSO options\nstatus: active\n" + C + "---\nResearch.\n",
    "Researches/002-sso/timeline.md": (
        "---\ntype: timeline\nid: sso\n" + C + "---\n# Timeline\n\n## 2026-07-02\n\n- Called Fabrikam about SSO.\n"
    ),
    "Researches/002-sso/scoping/scope.md": (
        "---\ntype: scoping_doc\ntitle: Scope\nid: scope\n" + C + "extra:\n  k_source: Researches/002-sso/scope.md\n---\nScope text.\n"
    ),
    "Researches/002-sso/artifacts/scope.md": "---\ntype: artifact\ntitle: Old scope deck\nid: scope\nstrength: corroborated\n"
    + C
    + "---\n",
    "Researches/002-sso/decisions/0001-use-okta.md": (
        "---\ntype: decision\ntitle: Use Okta\nstatus: Accepted\ndate: '2026-07-03'\nid: '1'\n"
        + C
        + "statements:\n  - content: Okta covers SAML\n    evidence: ['[[source/1|Board minutes]]']\n"
        "---\nSee [[scoping_doc/scope|the scope]] and [[decision/2]].\n"
    ),
    "Researches/002-sso/decisions/0002-maybe-keycloak.md": (
        "---\ntype: decision\ntitle: Maybe Keycloak\nstatus: Proposed\ndate: '2026-07-04'\nid: '2'\n" + C + "---\nAn idea.\n"
    ),
    "Researches/002-sso/signals/fabrikam-asked.md": (
        "---\ntype: signal\ntitle: Fabrikam asked for SSO\nid: fabrikam-asked\nstatus: corroborated\n" + C + "---\nAsked.\n"
    ),
    "Projects/007-acme/purchase-lists/kit.md": (
        "---\ntype: purchase_list\ntitle: Kit\nstatus: in_progress\nid: kit\n"
        + C
        + "statements:\n  - content: Two YubiKeys\n    evidence: []\n  - content: One laptop stand\n---\n"
    ),
    "Sources/1-board-minutes.md": "---\ntype: source\ntitle: Board minutes\norigin: Acme\nstrength: documented\n" + C + "---\n",
    "Companies/003-fabrikam/README.md": (
        "---\ntype: company\ntitle: Fabrikam\ntags: [client]\n" + C + "statements:\n  - content: Fabrikam is in Lisbon\n"
        "    attributed_to: '[[person/1|Robin Vale]]'\n---\n"
    ),
    "Projects/007-acme/scoping/scope.md": "---\ntype: scoping_doc\ntitle: Acme scope\nid: scope\n" + C + "---\nOther scope.\n",
    "Projects/007-acme/decisions/0001-wikilinks.md": (
        "---\ntype: decision\ntitle: Use wikilinks\nstatus: Accepted\nid: '4'\n"
        + C
        + "statements:\n  - content: Write [[Wiki-Link]] syntax for every reference\n---\n"
    ),
    "People/001-robin-vale/README.md": "---\ntype: person\ntitle: Robin Vale\ntags: []\n" + C + "---\n",
}


def _vault(tmp_path: Path, *, superseded_without_successor: bool = False) -> Path:
    vault = tmp_path / "vault"
    init_vault("conv", vault_root=vault, config_root=tmp_path / "cfg", pack="k")
    (vault / ".a2kay" / "ontology" / "scoping_doc.yml").write_text("name: scoping_doc\nfile_pattern: x\nwhen_to_use: old\n")
    for rel, text in FILES.items():
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(text, encoding="utf-8")
    if superseded_without_successor:
        (vault / "Researches/002-sso/decisions/0003-old.md").write_text(
            "---\ntype: decision\ntitle: Old\nstatus: Superseded\nid: '3'\n" + C + "---\n", encoding="utf-8"
        )
    return vault


def _plan(tmp_path: Path, **kw: bool) -> tuple[Path, ontology_v2.Plan]:
    vault = _vault(tmp_path, **kw)
    return vault, ontology_v2.plan(vault)


def _fm(vault: Path, rel: str) -> dict[str, object]:
    return dict(frontmatter_io.read(vault / rel).frontmatter)


def _apply(tmp_path: Path) -> Path:
    vault, plan = _plan(tmp_path)
    assert plan.blockers == []
    ontology_v2.apply(vault, plan, ontology_dir=vault / ".a2kay" / "ontology", jobs_dir=vault / ".a2kay" / "jobs")
    return vault


def test_a_dry_run_counts_and_writes_nothing(tmp_path: Path) -> None:
    vault, plan = _plan(tmp_path)
    before = {p: p.read_bytes() for p in vault.rglob("*.md")}
    assert plan.counts["scoping_doc → artifact"] == 2
    assert plan.counts["timeline → deleted (empty)"] == 1
    assert plan.counts["timeline → artifact (has entries)"] == 1
    assert plan.counts["decision (Proposed) → option"] == 1
    assert plan.counts["purchase_list → register"] == 1
    assert {p: p.read_bytes() for p in vault.rglob("*.md")} == before


def test_an_unmet_condition_blocks(tmp_path: Path) -> None:
    _, plan = _plan(tmp_path, superseded_without_successor=True)
    assert any("0003-old.md" in b and "superseded_by" in b for b in plan.blockers)


def test_statements_split_by_whether_anything_references_them(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    project = frontmatter_io.read(vault / "Projects/007-acme/README.md")
    assert "statements" not in project.frontmatter
    assert "## Statements\n\n- Prices doubled in 2025 (cited: vendor deck p.4)" in project.body
    claims = {str(_fm(vault, str(p.relative_to(vault)))["title"]): p for p in (vault / "Projects/007-acme/claims").glob("*.md")}
    assert set(claims) == {"Acme runs 12k devices", "Budget approved"}
    budget = _fm(vault, str(claims["Budget approved"].relative_to(vault)))
    assert budget["status"] == "supported"
    assert budget["evidence"] == ["[[source/1|Board minutes]]"]
    signal = _fm(vault, "Projects/007-acme/signals/robin-wants-sso-first.md")
    assert signal["attributed_to"] == "[[person/1|Robin Vale]]"


def test_a_company_statement_becomes_a_root_claim(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    (claim,) = (vault / "Claims").glob("*.md")
    doc = frontmatter_io.read(claim)
    assert doc.frontmatter["title"] == "Fabrikam is in Lisbon"
    assert "Attributed to [[person/1|Robin Vale]]" in doc.body


def test_a_decision_statement_is_a_claim_the_decision_rests_on(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    decision = _fm(vault, "Researches/002-sso/decisions/0001-use-okta.md")
    assert decision["status"] == "accepted"
    (based_on,) = decision["based_on"]  # type: ignore[misc]
    assert str(based_on).startswith("[[claim/")


def test_moves_keep_extra_and_links_follow(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    assert not (vault / "Researches/002-sso/scoping/scope.md").exists()
    (moved_path,) = list((vault / "Researches/002-sso/artifacts").glob("scope-*.md"))
    moved = _fm(vault, str(moved_path.relative_to(vault)))
    assert moved["doc_type"] == "scoping"
    assert moved["extra"] == {"k_source": "Researches/002-sso/scope.md"}
    body = frontmatter_io.read(vault / "Researches/002-sso/decisions/0001-use-okta.md").body
    assert f"[[artifact/{moved_path.stem}|the scope]]" in body
    assert "[[option/1]]" in body


def test_timelines_and_purchase_lists(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    assert not (vault / "Projects/007-acme/timeline.md").exists()
    log = frontmatter_io.read(vault / "Researches/002-sso/artifacts/timeline.md")
    assert log.frontmatter["doc_type"] == "timeline"
    assert "Called Fabrikam about SSO" in log.body
    register = _fm(vault, "Projects/007-acme/registers/kit/README.md")
    assert register["item_kind"] == "purchase"
    items = sorted(p.name for p in (vault / "Projects/007-acme/registers/kit").glob("0*.md"))
    assert items == ["0001-two-yubikeys.md", "0002-one-laptop-stand.md"]


def test_values_are_mapped(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    signal = _fm(vault, "Researches/002-sso/signals/fabrikam-asked.md")
    assert signal["status"] == "live"
    assert signal["date"] == "2026-07-01T10:00:00Z"
    assert _fm(vault, "Researches/002-sso/artifacts/scope.md")["strength"] == "reported"
    option = next((vault / "Researches/002-sso/options").glob("1-*.md"))
    assert frontmatter_io.read(option).frontmatter["status"] == "proposed"


def test_the_converted_vault_validates_clean(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    assert not (vault / ".a2kay" / "ontology" / "scoping_doc.yml").exists()
    c = build_components("conv", vault_root=vault, config_root=tmp_path / "cfg")
    assert not {"scoping_doc", "timeline", "statement", "purchase_list"} & set(c.ontology.schemas)
    report = asyncio.run(c.graph_router.doctor())
    blocking = [r for r in report.schema_findings if r.severity == "block"]
    assert blocking == []
    assert report.broken_refs == []


# --- the command: safety around a vault someone lives in ------------------------------


def _git(vault: Path, *args: str) -> str:
    import subprocess  # noqa: PLC0415

    return subprocess.run(["git", "-C", str(vault), *args], check=True, capture_output=True, text=True).stdout


def _committed_vault(tmp_path: Path) -> Path:
    vault = _vault(tmp_path)
    (vault / "roadmap.md").write_text("# Roadmap\n", encoding="utf-8")
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "v1")
    _git(vault, "config", "user.name", "T")
    _git(vault, "config", "user.email", "t@example.com")
    return vault


def _convert(vault: Path, tmp_path: Path, *, apply: bool) -> int:
    from a2kay.cli.convert_v2 import convert_v2  # noqa: PLC0415

    return convert_v2(vault, instance="conv", config=tmp_path / "cfg", report=tmp_path / "report.md", apply=apply)


def test_an_unrelated_edit_is_left_uncommitted(tmp_path: Path) -> None:
    vault = _committed_vault(tmp_path)
    (vault / "roadmap.md").write_text("# Roadmap\n\nmine, not yet committed\n", encoding="utf-8")

    assert _convert(vault, tmp_path, apply=True) == 0

    assert _git(vault, "status", "--porcelain").strip() == "M roadmap.md"
    assert "roadmap.md" not in _git(vault, "show", "--name-only", "--format=", "HEAD")
    assert _git(vault, "log", "-1", "--format=%s").strip() == "convert: ontology v2 (ADR 0043)"


def test_a_dirty_file_in_the_way_stops_the_apply(tmp_path: Path) -> None:
    vault = _committed_vault(tmp_path)
    scope = vault / "Researches/002-sso/scoping/scope.md"
    scope.write_text(scope.read_text(encoding="utf-8") + "an edit\n", encoding="utf-8")

    assert _convert(vault, tmp_path, apply=True) == 1

    assert scope.exists(), "nothing was written"
    assert "Researches/002-sso/scoping/scope.md: has uncommitted changes" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_a_dry_run_reports_and_changes_nothing(tmp_path: Path) -> None:
    vault = _committed_vault(tmp_path)

    assert _convert(vault, tmp_path, apply=False) == 0

    assert _git(vault, "status", "--porcelain").strip() == ""
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "- scoping_doc → artifact: 2" in report
    assert "Mode: dry run" in report


def test_an_artifact_id_is_unique_across_the_vault(tmp_path: Path) -> None:
    """A slug-named kind's id is its file name, vault-wide: two scoping docs named `scope`
    in different projects cannot both become `artifact/scope`."""
    vault = _apply(tmp_path)
    ids = sorted(p.stem for p in vault.glob("*/*/artifacts/scope*.md"))
    assert ids == ["scope", "scope-2", "scope-3"]


def test_a_wikilink_naming_no_entity_stays_text(tmp_path: Path) -> None:
    vault = _apply(tmp_path)
    body = frontmatter_io.read(vault / "Projects/007-acme/decisions/0001-wikilinks.md").body
    assert "- Write `[[Wiki-Link]]` syntax for every reference" in body
