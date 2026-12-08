"""The doctor's content checks (content-homes, a2kay-2z1).

`validate_vault` said 0 findings on a vault with null titles, link markup in titles,
`../x.md` links, labels naming another entity, duplicates and facts hiding in `extra`.
Each check has a fixture that fires it and one that does not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import SchemaFindingRow, ValidateVaultReport


def _doctor(tmp_path: Path, files: dict[str, str]) -> ValidateVaultReport:
    v = build_vault(tmp_path)
    for rel, text in files.items():
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    index_vault(v.layout.vault_root, v.ontology.schemas, v.graph)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return run(GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root).doctor())


def _org(title: str, body: str = "A fictional supplier.\n", extra: str = "") -> str:
    return f"---\ntype: org\ntitle: {title!r}\n{extra}---\n{body}"


def _of(report: ValidateVaultReport, check: str) -> list[SchemaFindingRow]:
    return [f for f in report.schema_findings if f.check == check]


def test_a_missing_title_is_the_kinds_required_field(tmp_path: Path) -> None:
    """A title a kind requires is `required_field`, at write and in the doctor alike: no second check for it."""
    report = _doctor(tmp_path, {"Notes/acme.md": "---\ntype: note\n---\nNo title here.\n"})

    (finding,) = _of(report, "required_field")
    assert "note/acme" in finding.reason
    assert finding.severity == "block"


def test_link_markup_in_a_title_is_found(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {"Orgs/001-acme/README.md": _org("[[Acme]]"), "Orgs/002-zephyr/README.md": _org("Zephyr")},
    )

    (finding,) = _of(report, "title_markup")
    assert "org/1" in finding.reason


def test_a_relative_md_link_in_prose_is_found_and_a_code_example_is_not(tmp_path: Path) -> None:
    body = "See [spec](../acme/readme.md) and `[spec](../acme/readme.md)` and [site](https://example.com/a.md).\n"
    report = _doctor(tmp_path, {"Orgs/001-acme/README.md": _org("Acme", body)})

    (finding,) = _of(report, "path_link")
    assert "org/1" in finding.reason


def test_a_label_naming_another_entity_is_found(tmp_path: Path) -> None:
    files = {
        "Orgs/001-acme/README.md": _org("Acme rollout"),
        "Orgs/002-zephyr/README.md": _org("Zephyr pilot"),
        "Orgs/003-fabrikam/README.md": _org("Fabrikam", "Works with [[org/1|Zephyr pilot]] and [[org/1|Acme]].\n"),
    }
    report = _doctor(tmp_path, files)

    (finding,) = _of(report, "link_label_mismatch")
    assert "org/3" in finding.reason
    assert "org/1" in finding.reason


def test_two_entities_with_one_title_are_found(tmp_path: Path) -> None:
    files = {
        "Orgs/001-fabrikam/README.md": _org("Fabrikam"),
        "Orgs/002-fabrikam/README.md": _org("fabrikam "),
        "Orgs/003-zephyr/README.md": _org("Zephyr"),
    }
    report = _doctor(tmp_path, files)

    (finding,) = _of(report, "duplicate_entity")
    assert "org/1" in finding.reason
    assert "org/2" in finding.reason
    assert "org/3" not in finding.reason


def test_the_same_long_body_twice_is_found(tmp_path: Path) -> None:
    body = "Acme supplies widgets to the fictional town of Zephyr. " * 5 + "\n"
    files = {"Orgs/001-acme/README.md": _org("Acme", body), "Orgs/002-contoso/README.md": _org("Contoso", body)}

    (finding,) = _of(_doctor(tmp_path, files), "duplicate_body")
    assert "same body" in finding.reason
    assert finding.severity == "warn"


def test_stubs_with_an_empty_or_heading_only_body_are_not_duplicates(tmp_path: Path) -> None:
    stub = "# Stub org\n\n" + "## Notes\n\n" * 30
    files = {
        "Orgs/001-acme/README.md": _org("Acme", stub),
        "Orgs/002-contoso/README.md": _org("Contoso", stub),
        "Orgs/003-zephyr/README.md": _org("Zephyr", "\n" * 300),
        "Orgs/004-initech/README.md": _org("Initech", "\n" * 300),
    }

    assert _of(_doctor(tmp_path, files), "duplicate_entity") == []


def test_a_declared_key_hiding_in_extra_is_found(tmp_path: Path) -> None:
    research = "---\ntype: research\ntitle: Harness survey\nextra:\n  horizon: ongoing\n  name: Harness survey\n---\nBody.\n"
    report = _doctor(tmp_path, {"Researches/042-harness/readme.md": research})

    (finding,) = _of(report, "known_key_in_extra")
    assert finding.reason.endswith(
        "extra.horizon: a value for the declared field horizon belongs in horizon, not extra; move it to horizon"
    )
    assert "research/42" in finding.reason
    assert finding.severity == "block"


@pytest.mark.parametrize(
    ("files", "check"),
    [
        pytest.param(
            {
                "Orgs/001-acme/README.md": _org("Acme rollout", extra="aliases: [P7]\n"),
                "Orgs/002-fabrikam/README.md": _org("Fabrikam", "Works with [[org/1|P7]].\n"),
            },
            "link_label_mismatch",
            id="a-label-that-is-an-alias-of-the-target",
        ),
        pytest.param(
            {
                "Researches/042-harness/readme.md": (
                    "---\ntype: research\ntitle: Harness survey\nextra:\n  title: Harness survey\n---\nBody.\n"
                )
            },
            "known_key_in_extra",
            id="a-matching-key-in-extra",
        ),
    ],
)
def test_a_lookalike_that_is_fine_is_not_reported(tmp_path: Path, files: dict[str, str], check: str) -> None:
    assert _of(_doctor(tmp_path, files), check) == []


@pytest.mark.parametrize(
    ("title", "label", "refused"),
    [
        pytest.param("Buy Grundig 65GQ800A at 47,999", "GQ800A", False, id="a-model-code-inside-a-longer-code"),
        pytest.param("Buy Grundig 65GQ800A at 47,999", "65gq800a", False, id="the-whole-code-in-other-case"),
        pytest.param("Buy LG 65QNED70B6C", "LG verdict", False, id="a-name-word-and-a-word-of-the-author"),
        pytest.param("Which 65-inch TV do we buy", "which TV", False, id="a-kind-word-beside-a-name-word"),
        pytest.param("At 65 inch every set draws complaints", "price-band claim", True, id="no-word-of-the-title"),
        pytest.param("Which 65-inch TV do we buy", "which", True, id="only-a-stopword-is-shared"),
        pytest.param("Buy Grundig 65GQ800A", "GQ900B", True, id="another-model-code"),
    ],
)
def test_a_label_is_accepted_when_it_shares_a_word_of_the_targets_names(tmp_path: Path, title: str, label: str, refused: bool) -> None:
    files = {"Orgs/001-target/README.md": _org(title), "Orgs/002-source/README.md": _org("Source", f"See [[org/1|{label}]].\n")}

    found = _of(_doctor(tmp_path, files), "link_label_mismatch")

    assert bool(found) is refused


def test_a_clean_entity_raises_no_content_finding(tmp_path: Path) -> None:
    report = _doctor(tmp_path, {"Orgs/001-acme/README.md": _org("Acme", "Works with [[org/1|Acme]].\n")})

    assert report.schema_findings == []


def _project(slug: str, title: str, number: int = 1) -> dict[str, str]:
    return {f"Projects/{number:03}-{slug}/README.md": f"---\ntype: project\ntitle: {title!r}\n---\n"}


def test_two_entities_under_one_parent_sharing_an_alias_are_found(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Projects/001-harbor/docs/brief.md": "---\ntype: doc\ntitle: Brief\naliases: [T12]\n---\n",
            "Projects/001-harbor/docs/plan.md": "---\ntype: doc\ntitle: Plan\naliases: [T12]\n---\n",
        },
    )

    (finding,) = _of(report, "duplicate_alias")
    assert "doc/brief" in finding.reason
    assert "doc/plan" in finding.reason
    assert finding.severity == "block"  # the severity a write refuses it at (ADR 0052)


def test_the_same_alias_under_two_parents_is_no_finding(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            **_project("dock", "Dock", 2),
            "Projects/001-harbor/docs/brief.md": "---\ntype: doc\ntitle: Brief\naliases: [T12]\n---\n",
            "Projects/002-dock/docs/plan.md": "---\ntype: doc\ntitle: Plan\naliases: [T12]\n---\n",
        },
    )

    assert _of(report, "duplicate_alias") == []


def test_an_alias_inside_a_project_that_hides_a_name_outside_is_found(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Orgs/001-acme/README.md": _org("Acme"),
            "Projects/001-harbor/docs/supplier.md": "---\ntype: doc\ntitle: Supplier brief\naliases: [Acme]\n---\n",
        },
    )

    (finding,) = _of(report, "shadowed_name")
    assert "doc/supplier" in finding.reason
    assert "org/1" in finding.reason
    assert finding.severity == "info"  # a work-down item: counted, never a failing exit (ADR 0072)


def test_a_title_inside_a_project_like_one_outside_is_no_shadowing(tmp_path: Path) -> None:
    """Nobody writes a long title as a link; a template title or an absorbed inbox item's is not a hazard (ADR 0052)."""
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Orgs/001-acme/README.md": _org("Acme"),
            "Projects/001-harbor/docs/acme.md": "---\ntype: doc\ntitle: Acme\n---\n",
        },
    )

    assert _of(report, "shadowed_name") == []


def test_the_same_name_in_two_kinds_at_one_scope_is_no_shadowing(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("acme", "Acme"),
            "Orgs/001-acme/README.md": _org("Acme"),
        },
    )

    assert _of(report, "shadowed_name") == []


def test_a_label_that_is_the_formatted_handle_names_its_target(tmp_path: Path) -> None:
    decision = "---\ntype: decision\ntitle: Adopt gauges\nhandle: 7\ndecided_by: '[[person/robin]]'\n---\nSee [[decision/3|ADR 0007]].\n"
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "People/robin/README.md": "---\ntype: person\ntitle: Robin Vale\n---\n",
            "Projects/001-harbor/decisions/0003-adopt-gauges.md": decision,
        },
    )

    assert _of(report, "link_label_mismatch") == []


def test_a_call_named_by_more_than_its_instant_is_found(tmp_path: Path) -> None:
    """a2kay-6x01.10: an id written before the kind said what an id is — the doctor holds it to `id.type` as a write does."""
    call = "---\ntype: conversation\ntitle: Harbor weekly\nstarted_at: '2026-09-30T15:30:00Z'\n---\nWe ship on Friday.\n"
    report = _doctor(
        tmp_path, {"Conversations/2026/09/2026-09-30_15-30-00Z.gmeet.md": call, "Conversations/2026/09/2026-09-30_16-00-00Z.md": call}
    )

    (finding,) = _of(report, "invalid_id")
    assert "2026-09-30_15-30-00Z.gmeet" in finding.reason
    assert finding.severity == "block"
