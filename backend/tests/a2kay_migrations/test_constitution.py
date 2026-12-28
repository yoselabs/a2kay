"""The vault's constitution keeps only the owner's rules (ADR 0056, ``a2kay_migrations/ontology/constitution.py``)."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

import pytest

from a2kay.app import init_vault
from a2kay.core.vault import constitution
from a2kay.core.vault.layout import CONSTITUTION_STUB
from a2kay_migrations.migrate import migrate_vault, plan_migration
from a2kay_migrations.ontology.constitution import shipped_versions, strip_kernel_rules

#: The text a vault was seeded with: the last one in the shipped list (the list is final, ADR 0056), not the
#: current file, which a later change may edit.
_SEEDED = Path(str(files("a2kay_migrations.ontology"))) / "kernel_constitutions" / "11-fb4c5e7.md"
_NATURE = _SEEDED.read_text(encoding="utf-8").split("## nature", 1)[1].split("## evidence", 1)[0]

#: A fictional owner's file: the kernel's text as an older init seeded it (rewrapped, one rule renamed by hand
#: from `claim`), with the owner's own rules between.
_OWNER = f"""\
## global

This is an analyst's notebook: observations are logged as they happen,
assessments are what we judge from them, and options, decisions, questions and experiments are what we do
about it. Documents are ours (`doc`), theirs (`source`), a conversation (`call`) or not yet sorted (`inbox`).
What a person said is an observation `attributed_to` them, never an assessment.

Harbor notes name the berth first.

## strength

- **Decompose only on reference.** A piece of a document becomes its own `observation`, `assessment`,
  `decision` or `question` only when another entity links to it or it has a status of its
  own. Everything else stays text in the document. Do not make a one-line entity for every
  citation, or for a fact nothing will ever look up again.
- Robin Vale's tide tables are `measured`; Acme's brochures are `reported`.

## nature
{_NATURE}
## evidence

- **An assessment has no strength of its own.** Read it off the entities in its `evidence`, and say
  which it is when you repeat the assessment. An assessment with no evidence yet has nothing behind it:
  say that, do not round it up.

## berth

- A berth is named by its pier number, never by the ship in it.
"""


def test_the_kernels_text_goes_and_the_owners_stays_in_place() -> None:
    stripped = strip_kernel_rules(_OWNER)
    assert stripped is not None
    kept = constitution.parse(stripped.text)
    assert kept.global_body == "Harbor notes name the berth first."
    assert kept.sections == {
        "strength": "- Robin Vale's tide tables are `measured`; Acme's brochures are `reported`.",
        "berth": "- A berth is named by its pier number, never by the ship in it.",
    }
    assert stripped.text.index("Harbor notes") < stripped.text.index("Robin Vale") < stripped.text.index("pier number")
    assert stripped.text.startswith(CONSTITUTION_STUB)
    assert stripped.removed == {"global": 1, "strength": 1, "nature": 7, "evidence": 1}
    assert stripped.kept == {"global": 1, "strength": 1, "berth": 1}
    assert strip_kernel_rules(stripped.text) is None, "a second pass finds nothing of the kernel's"


@pytest.mark.parametrize("version", sorted(shipped_versions()))
def test_a_file_that_is_a_shipped_seed_becomes_the_stub(version: str) -> None:
    stripped = strip_kernel_rules(shipped_versions()[version])
    assert stripped is not None
    assert stripped.text == CONSTITUTION_STUB
    assert stripped.kept == {}


@pytest.mark.parametrize(
    "text",
    [
        "## global\n\nHarbor notes name the berth first.\n",
        CONSTITUTION_STUB,
        "",
        # Close to a kernel rule is not the kernel's rule: one changed word keeps it.
        "## strength\n\n- **Strength describes the evidence, not your belief in it.**\n",
    ],
)
def test_a_file_with_nothing_of_the_kernels_is_left(text: str) -> None:
    assert strip_kernel_rules(text) is None


def test_migrate_reports_what_it_removed_and_kept_and_a_second_run_is_silent(tmp_path: Path) -> None:
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout.constitution_path.write_text(_OWNER, encoding="utf-8")
    said: list[str] = []
    plan_migration(layout, said.append)
    assert layout.constitution_path.read_text(encoding="utf-8") == _OWNER
    said.clear()
    migrate_vault(layout, said.append)
    report = [s for s in said if "constitution.md" in s]
    assert len(report) == 1
    assert "removed the kernel's rules" in report[0]
    assert "nature (7)" in report[0]
    assert "kept yours: berth (1), global (1), strength (1)" in report[0]
    assert "Robin Vale" in layout.constitution_path.read_text(encoding="utf-8")
    said.clear()
    migrate_vault(layout, said.append)
    assert not [s for s in said if "constitution.md" in s]


def test_refresh_ontology_constitution_is_not_a_thing_anymore(tmp_path: Path) -> None:
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout.constitution_path.write_text("## global\n\nHarbor notes name the berth first.\n", encoding="utf-8")
    said: list[str] = []
    migrate_vault(layout, said.append, refresh_ontology=["constitution"])
    assert any("--refresh-ontology constitution" in s and "only your own rules" in s for s in said)
    assert "Harbor notes" in layout.constitution_path.read_text(encoding="utf-8")
