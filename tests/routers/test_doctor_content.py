"""The doctor's content checks (content-homes, a2kay-2z1).

`validate_vault` said 0 findings on a vault with null titles, link markup in titles,
`../x.md` links, labels naming another entity, duplicates and facts hiding in `extra`.
Each check has a fixture that fires it and one that does not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _doctor(tmp_path: Path, files: dict[str, str]) -> Any:
    v = build_vault(tmp_path)
    for rel, text in files.items():
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    index_vault(v.layout.vault_root, v.ontology.schemas, v.graph)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return run(GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root).doctor())


def _company(title: str, body: str = "A fictional supplier.\n", extra: str = "") -> str:
    return f"---\ntype: company\ntitle: {title!r}\n{extra}---\n{body}"


def _of(report: Any, check: str) -> list[Any]:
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
        {"Companies/001-acme/README.md": _company("[[Acme]]"), "Companies/002-zephyr/README.md": _company("Zephyr")},
    )

    (finding,) = _of(report, "title_markup")
    assert "company/1" in finding.reason


def test_a_relative_md_link_in_prose_is_found_and_a_code_example_is_not(tmp_path: Path) -> None:
    body = "See [spec](../acme/readme.md) and `[spec](../acme/readme.md)` and [site](https://example.com/a.md).\n"
    report = _doctor(tmp_path, {"Companies/001-acme/README.md": _company("Acme", body)})

    (finding,) = _of(report, "path_link")
    assert "company/1" in finding.reason


def test_a_label_naming_another_entity_is_found(tmp_path: Path) -> None:
    files = {
        "Companies/001-acme/README.md": _company("Acme rollout"),
        "Companies/002-zephyr/README.md": _company("Zephyr pilot"),
        "Companies/003-fabrikam/README.md": _company("Fabrikam", "Works with [[company/1|Zephyr pilot]] and [[company/1|Acme]].\n"),
    }
    report = _doctor(tmp_path, files)

    (finding,) = _of(report, "link_label_mismatch")
    assert "company/3" in finding.reason
    assert "company/1" in finding.reason


def test_two_entities_with_one_title_are_found(tmp_path: Path) -> None:
    files = {
        "Companies/001-fabrikam/README.md": _company("Fabrikam"),
        "Companies/002-fabrikam/README.md": _company("fabrikam "),
        "Companies/003-zephyr/README.md": _company("Zephyr"),
    }
    report = _doctor(tmp_path, files)

    (finding,) = _of(report, "duplicate_entity")
    assert "company/1" in finding.reason
    assert "company/2" in finding.reason
    assert "company/3" not in finding.reason


def test_the_same_long_body_twice_is_found(tmp_path: Path) -> None:
    body = "Acme supplies widgets to the fictional town of Zephyr. " * 5 + "\n"
    files = {"Companies/001-acme/README.md": _company("Acme", body), "Companies/002-contoso/README.md": _company("Contoso", body)}

    (finding,) = _of(_doctor(tmp_path, files), "duplicate_body")
    assert "same body" in finding.reason
    assert finding.severity == "warn"


def test_stubs_with_an_empty_or_heading_only_body_are_not_duplicates(tmp_path: Path) -> None:
    stub = "# Stub company\n\n" + "## Notes\n\n" * 30
    files = {
        "Companies/001-acme/README.md": _company("Acme", stub),
        "Companies/002-contoso/README.md": _company("Contoso", stub),
        "Companies/003-zephyr/README.md": _company("Zephyr", "\n" * 300),
        "Companies/004-initech/README.md": _company("Initech", "\n" * 300),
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
                "Companies/001-acme/README.md": _company("Acme rollout", extra="aliases: [P7]\n"),
                "Companies/002-fabrikam/README.md": _company("Fabrikam", "Works with [[company/1|P7]].\n"),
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


def test_a_clean_entity_raises_no_content_finding(tmp_path: Path) -> None:
    report = _doctor(tmp_path, {"Companies/001-acme/README.md": _company("Acme", "Works with [[company/1|Acme]].\n")})

    assert report.schema_findings == []


def _project(slug: str, title: str, number: int = 1) -> dict[str, str]:
    return {f"Projects/{number:03}-{slug}/README.md": f"---\ntype: project\ntitle: {title!r}\n---\n"}


def test_two_entities_under_one_parent_sharing_an_alias_are_found(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Projects/001-harbor/artifacts/brief.md": "---\ntype: artifact\ntitle: Brief\naliases: [T12]\n---\n",
            "Projects/001-harbor/artifacts/plan.md": "---\ntype: artifact\ntitle: Plan\naliases: [T12]\n---\n",
        },
    )

    (finding,) = _of(report, "duplicate_alias")
    assert "artifact/brief" in finding.reason
    assert "artifact/plan" in finding.reason


def test_the_same_alias_under_two_parents_is_no_finding(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            **_project("dock", "Dock", 2),
            "Projects/001-harbor/artifacts/brief.md": "---\ntype: artifact\ntitle: Brief\naliases: [T12]\n---\n",
            "Projects/002-dock/artifacts/plan.md": "---\ntype: artifact\ntitle: Plan\naliases: [T12]\n---\n",
        },
    )

    assert _of(report, "duplicate_alias") == []


def test_an_alias_inside_a_project_that_hides_a_name_outside_is_found(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Companies/001-acme/README.md": _company("Acme"),
            "Projects/001-harbor/artifacts/supplier.md": "---\ntype: artifact\ntitle: Supplier brief\naliases: [Acme]\n---\n",
        },
    )

    (finding,) = _of(report, "shadowed_name")
    assert "artifact/supplier" in finding.reason
    assert "company/1" in finding.reason
    assert finding.severity == "warn"


def test_a_title_inside_a_project_like_one_outside_is_no_shadowing(tmp_path: Path) -> None:
    """Nobody writes a long title as a link; a template title or an absorbed capture's is not a hazard (ADR 0052)."""
    report = _doctor(
        tmp_path,
        {
            **_project("harbor", "Harbor"),
            "Companies/001-acme/README.md": _company("Acme"),
            "Projects/001-harbor/artifacts/acme.md": "---\ntype: artifact\ntitle: Acme\n---\n",
        },
    )

    assert _of(report, "shadowed_name") == []


def test_the_same_name_in_two_kinds_at_one_scope_is_no_shadowing(tmp_path: Path) -> None:
    report = _doctor(
        tmp_path,
        {
            **_project("acme", "Acme"),
            "Companies/001-acme/README.md": _company("Acme"),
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
    call = "---\ntype: call\ntitle: Harbor weekly\nrecorded_at: '2026-09-30T15:30:00Z'\n---\nWe ship on Friday.\n"
    report = _doctor(tmp_path, {"Calls/2026/09/2026-09-30_15-30-00Z.gmeet.md": call, "Calls/2026/09/2026-09-30_16-00-00Z.md": call})

    (finding,) = _of(report, "invalid_id")
    assert "2026-09-30_15-30-00Z.gmeet" in finding.reason
    assert finding.severity == "block"
