"""A set holds each member once; a link inside an object is a link (sets-and-nested-links)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import LinkTargetKindError, ValidationFailedError
from tests._helpers import as_map, as_str, maps, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _checks(err: pytest.ExceptionInfo[ValidationFailedError]) -> list[tuple[str, str]]:
    return [(as_str(f["check"]), as_str(f.get("field", ""))) for f in maps(err.value.details["findings"])]


def _version(c: Components, ref: str) -> str:
    version: str = run(c.entity_router.read(ref=ref)).meta.version
    return version


# --- a set holds each member once (a2kay-b8i1) -------------------------------------------------


def test_a_create_with_one_link_twice_is_refused(c: Components) -> None:
    run(c.entity_router.create(type_="assessment", fields={"source_lost": "fixture"}, title="Small teams ship faster", body="Notes.\n"))

    with pytest.raises(ValidationFailedError) as err:
        run(
            c.entity_router.create(
                type_="assessment",
                title="Lint helps",
                fields={"source_lost": "fixture", "depends_on": ["assessment/1", "[[assessment/1]]"]},
                body="Notes.\n",
            )
        )

    assert ("duplicate_member", "depends_on") in _checks(err)
    assert "assessment/1" in str(err.value.details["findings"])


def test_a_hand_edited_duplicate_is_reported(c: Components, tmp_path: Path) -> None:
    run(c.entity_router.create(type_="person", title="Ana Lima", fields={"tags": ["founder"]}))
    (path,) = (tmp_path / "vault").glob("People/*ana-lima/README.md")
    path.write_text(path.read_text(encoding="utf-8").replace("- founder", "- founder\n  - founder", 1), encoding="utf-8")
    run(c.admin_router.reconcile())

    report = run(c.graph_router.doctor())

    assert [(r.check, r.type) for r in report.schema_findings if r.check == "duplicate_member"] == [("duplicate_member", "person")]


def test_two_employment_items_for_one_org_are_duplicates(c: Components) -> None:
    acme = run(c.entity_router.create(type_="org", title="Acme")).ref
    twice = [{"company": acme, "role": "cto"}, {"company": f"[[{acme}]]", "role": "ceo"}]

    with pytest.raises(ValidationFailedError) as err:
        run(c.entity_router.create(type_="person", title="Ana Lima", fields={"employment": twice}))

    assert ("duplicate_member", "employment") in _checks(err)


def test_two_items_told_apart_by_id_are_not_duplicates(c: Components) -> None:
    acme = run(c.entity_router.create(type_="org", title="Acme")).ref
    twice = [{"id": "a", "company": acme, "until": "2020"}, {"id": "b", "company": acme}]

    run(c.entity_router.create(type_="person", title="Ana Lima", fields={"employment": twice}))


# --- a link inside an object is a link (a2kay-w99n) --------------------------------------------


def test_a_link_to_nothing_inside_an_object_is_refused(c: Components, tmp_path: Path) -> None:
    ref = run(c.entity_router.create(type_="person", title="Ana Lima", fields={"relationship": {"trust": "high"}})).ref
    (path,) = (tmp_path / "vault").glob("People/*ana-lima/README.md")
    before = path.read_text(encoding="utf-8")

    with pytest.raises(ValidationFailedError) as err:
        run(c.entity_router.update(ref=ref, version=_version(c, ref), add={"relationship": {"influences": ["[[person/nobody]]"]}}))

    assert [check for check, _ in _checks(err)] == ["link_not_found"]
    assert path.read_text(encoding="utf-8") == before


def test_a_link_to_the_wrong_kind_inside_an_object_is_refused(c: Components) -> None:
    run(c.entity_router.create(type_="assessment", fields={"source_lost": "fixture"}, title="Small teams ship faster", body="Notes.\n"))

    with pytest.raises(LinkTargetKindError, match=r"relationship\.influences"):
        run(c.entity_router.create(type_="person", title="Ana Lima", fields={"relationship": {"influences": ["[[assessment/1]]"]}}))


def test_a_name_inside_an_object_binds_and_reads_as_a_link(c: Components, tmp_path: Path) -> None:
    robin = run(c.entity_router.create(type_="person", title="Robin Vale")).ref
    ref = run(c.entity_router.create(type_="person", title="Ana Lima", fields={"relationship": {"trust": "high"}})).ref

    run(c.entity_router.update(ref=ref, version=_version(c, ref), add={"relationship": {"influences": ["Robin Vale"]}}))

    (path,) = (tmp_path / "vault").glob("People/*ana-lima/README.md")
    assert f"[[{robin}|Robin Vale]]" in path.read_text(encoding="utf-8")
    relationship = run(c.entity_router.read(ref=ref)).fields["relationship"]
    assert as_map(relationship)["influences"] == [{"ref": robin, "title": "Robin Vale"}]


def test_a_link_inside_an_object_is_no_backlink(c: Components) -> None:
    robin = run(c.entity_router.create(type_="person", title="Robin Vale")).ref
    run(c.entity_router.create(type_="person", title="Ana Lima", fields={"relationship": {"influences": [robin]}}))

    assert [e.edge_type for e in c.graph.backlinks(f"kay://entity/{robin}")] == []
