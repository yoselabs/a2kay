"""`a2kay doctor`: every file on disk against the rules a write applies (vault-doctor, a2kay-bqc).

Data reaches the vault without passing those rules — a hand edit on the repository, a
migration script, a pull. The doctor reads every file and reports what a write would have
refused or warned about, plus files that do not parse, in one report.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.validation import DEFAULT_SEVERITY, ValidationService
from tests._cli import run_cli
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from a2kay.wire.models import SchemaFindingRow, ValidateVaultReport
    from tests.conftest import Vault

_GOOD = "---\ntype: org\ntitle: Acme\n---\nA fictional supplier.\n"


def _vault(tmp_path: Path, files: dict[str, str]) -> tuple[Vault, GraphRouter]:
    v = build_vault(tmp_path)
    for rel, text in files.items():
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    index_vault(v.layout.vault_root, v.ontology.schemas, v.graph)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return v, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _checks(report: ValidateVaultReport) -> dict[str, list[SchemaFindingRow]]:
    out: dict[str, list[SchemaFindingRow]] = {}
    for f in report.schema_findings:
        out.setdefault(f.check, []).append(f)
    return out


def test_a_hand_edit_that_breaks_a_write_rule_is_found(tmp_path: Path) -> None:
    v, router = _vault(tmp_path, {"Projects/007-acme/README.md": "---\ntype: project\n---\nbody\n"})
    before = _tree(v.layout.vault_root)

    report = run(router.doctor())

    (finding,) = _checks(report)["required_field"]
    assert "project/7" in finding.reason
    assert "title" in finding.reason
    assert _tree(v.layout.vault_root) == before


def test_an_unparseable_file_is_found(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Projects/007-acme/README.md": "---\ntype: project\ntitle: [unclosed\n---\n"})

    (finding,) = _checks(run(router.doctor()))["frontmatter_parse"]

    assert "Projects/007-acme/README.md" in finding.reason
    assert finding.severity == "block"


def test_the_doctor_carries_the_validate_vault_findings(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Orgs/94-vestaboard/README.md": "---\ntype: org\ntitle: Vestaboard\n---\n"})

    report = run(router.doctor())

    assert [f.check for f in report.schema_findings] == ["unplaced_file"]
    assert report.summary["unplaced_file"] == 1


def test_a_clean_vault_has_no_findings(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Orgs/007-acme/README.md": _GOOD})

    report = run(router.doctor())

    assert report.schema_findings == []
    assert report.broken_refs == []


def test_the_command_exits_one_on_a_finding_and_zero_when_clean(tmp_path: Path) -> None:
    v, _ = _vault(tmp_path, {"Orgs/007-acme/README.md": _GOOD})
    v.close()
    readme = v.layout.vault_root / "Orgs/007-acme/README.md"
    args = ["--vault", str(v.layout.vault_root), "--instance", v.instance, "--config", str(tmp_path / "config"), "doctor"]

    clean = run_cli(*args)
    readme.write_text("---\ntype: org\n---\nA fictional supplier.\n", encoding="utf-8")
    broken = run_cli(*args)

    assert clean.returncode == 0, clean.stderr
    assert broken.returncode == 1, broken.stderr
    assert "required_field" in broken.stdout


def test_a_text_citation_on_a_statement_is_clean(tmp_path: Path) -> None:
    note = (
        "---\ntype: note\ntitle: Acme\nstatements:\n  - content: Acme ships weekly\n"
        "    citations: ['Acme blog — https://example.com/acme']\n---\nA fictional supplier.\n"
    )
    _, router = _vault(tmp_path, {"Notes/acme.md": note})

    assert run(router.doctor()).schema_findings == []


def test_the_doctor_takes_each_severity_from_the_one_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR 0052 parity: a check's tier is set once, so moving it moves a write and the doctor together."""
    _, router = _vault(tmp_path, {"Projects/007-acme/README.md": "---\ntype: project\n---\nbody\n"})
    assert _checks(run(router.doctor()))["required_field"][0].severity == "block"

    monkeypatch.setitem(DEFAULT_SEVERITY, "required_field", "warn")
    moved = _checks(run(router.doctor()))["required_field"][0].severity
    monkeypatch.setitem(DEFAULT_SEVERITY, "required_field", "info")
    info = _checks(run(router.doctor()))["required_field"][0].severity

    assert (moved, info) == ("warn", "info")


def test_a_removed_plugin_reports_at_the_severity_a_write_refuses_it(tmp_path: Path) -> None:
    note = "---\ntype: org\ntitle: Acme\ncrm.stage: warm\n---\nA fictional supplier.\n"
    v, router = _vault(tmp_path, {"Orgs/007-acme/README.md": note})
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)

    rows = [f for f in run(router.doctor()).schema_findings if f.check == "plugin_not_installed"]

    assert rows
    assert {f.severity for f in rows} == {validation.severity_for("plugin_not_installed", "org")} == {"block"}
