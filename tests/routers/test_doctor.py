"""`a2kay doctor`: every file on disk against the rules a write applies (vault-doctor, a2kay-bqc).

Data reaches the vault without passing those rules — a hand edit on the repository, a
migration script, a pull. The doctor reads every file and reports what a write would have
refused or warned about, plus files that do not parse, in one report.
"""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING, Any

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

_GOOD = "---\ntype: company\ntitle: Acme\n---\nA fictional supplier.\n"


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


def _checks(report: Any) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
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
    _, router = _vault(tmp_path, {"Companies/94-vestaboard/README.md": "---\ntype: company\ntitle: Vestaboard\n---\n"})

    report = run(router.doctor())

    assert [f.check for f in report.schema_findings] == ["unplaced_file"]
    assert report.summary["unplaced_file"] == 1


def test_a_clean_vault_has_no_findings(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Companies/007-acme/README.md": _GOOD})

    report = run(router.doctor())

    assert report.schema_findings == []
    assert report.broken_refs == []


def test_the_command_exits_one_on_a_finding_and_zero_when_clean(tmp_path: Path) -> None:
    v, _ = _vault(tmp_path, {"Companies/007-acme/README.md": _GOOD})
    v.close()
    readme = v.layout.vault_root / "Companies/007-acme/README.md"
    args = [sys.executable, "-m", "a2kay", "--vault", str(v.layout.vault_root), "--instance", v.instance]
    args += ["--config", str(tmp_path / "config"), "doctor"]

    clean = subprocess.run(args, capture_output=True, text=True, check=False)
    readme.write_text("---\ntype: company\n---\nA fictional supplier.\n", encoding="utf-8")
    broken = subprocess.run(args, capture_output=True, text=True, check=False)

    assert clean.returncode == 0, clean.stderr
    assert broken.returncode == 1, broken.stderr
    assert "required_field" in broken.stdout


def test_a_text_citation_on_a_statement_is_clean(tmp_path: Path) -> None:
    company = (
        "---\ntype: company\ntitle: Acme\nstatements:\n  - content: Acme ships weekly\n"
        "    citations: ['Acme blog — https://example.com/acme']\n---\nA fictional supplier.\n"
    )
    _, router = _vault(tmp_path, {"Companies/007-acme/README.md": company})

    assert run(router.doctor()).schema_findings == []
