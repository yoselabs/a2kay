"""Write bugs from mcp-feedback r3 §4 (W1, W3, W4, W5), a2kay-p0h0.82-.85."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import AppError
from a2kay.wire.models import BodyEdit
from tests._helpers import as_str, maps, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _version(c: Components, ref: str) -> str:
    v: str = run(c.entity_router.read(ref=ref, section="*")).meta.version
    return v


# W3 — a forced delete of a parent left its children at the top level.
def test_force_does_not_delete_a_parent_with_children(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    child = run(c.entity_router.create(type_="assessment", fields={"source_lost": "fixture"}, title="C", parent="project/1", body="x")).ref
    with pytest.raises(AppError) as err:
        run(c.entity_router.delete(ref="project/1", force=True))
    assert "children" in str(err.value)
    assert run(c.entity_router.read(ref=child)).ancestors


# W4 — a move kept the version, so a writer holding the old one passed its check.
def test_a_move_changes_the_version(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    run(c.entity_router.create(type_="project", id_="2", title="Q", body="Notes.\n"))
    ref = run(c.entity_router.create(type_="assessment", fields={"source_lost": "fixture"}, title="C", parent="project/1", body="x")).ref
    before = _version(c, ref)
    run(c.entity_router.update(ref=ref, version=before, parent="project/2"))
    assert _version(c, ref) != before
    with pytest.raises(AppError):
        run(c.entity_router.update(ref=ref, version=before, fields={"status": "supported"}))


# W5 — a partial read's version with `~part` stripped replaced the whole body.
_LONG = "".join(f"## Part {i}\n\n" + "words " * 400 + "\n\n" for i in range(12))


def test_a_partial_version_without_its_suffix_cannot_replace_the_body(c: Components) -> None:
    ref = run(c.entity_router.create(type_="inbox", title="Long", body=_LONG)).ref
    cut = run(c.entity_router.read(ref=ref)).meta.version
    assert cut.endswith("~part")
    with pytest.raises(AppError):
        run(c.entity_router.update(ref=ref, version=cut.removesuffix("~part"), body="gone"))
    assert "Part 11" in run(c.entity_router.read(ref=ref, section="*")).body


def test_a_partial_version_still_takes_edits_and_fields(c: Components) -> None:
    ref = run(c.entity_router.create(type_="inbox", title="Long", body=_LONG)).ref
    cut = run(c.entity_router.read(ref=ref)).meta.version
    run(c.entity_router.update(ref=ref, version=cut, fields={"title": "Longer"}))
    assert run(c.entity_router.read(ref=ref)).title == "Longer"


# W1 — a link left by a forced delete re-bound to a new entity of the same name.
def test_a_link_left_by_a_forced_delete_does_not_bind_to_a_namesake(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    blog = run(c.entity_router.create(type_="source", title="Vendor blog", body="x")).ref
    first: dict[str, object] = {"date": "2026-10-01", "derived_from": [blog]}
    sig = run(c.entity_router.create(type_="observation", title="Vendor blog post", parent="project/1", fields=first, body="x")).ref
    assessment = run(
        c.entity_router.create(
            type_="assessment", title="C", parent="project/1", fields={"source_lost": "fixture", "evidence": [sig]}, body="x"
        )
    ).ref
    run(c.entity_router.delete(ref=sig, force=True))
    later: dict[str, object] = {"date": "2026-10-02", "derived_from": [blog]}
    namesake = run(c.entity_router.create(type_="observation", title="Vendor blog post", parent="project/1", fields=later, body="x")).ref
    assert namesake != sig  # a deleted slug is not given out again (a2kay-p0h0.86)
    assert run(c.graph_router.query(backlinks_of=namesake)).items == []
    assert "evidence" not in run(c.entity_router.read(ref=assessment)).fields


# r9 — a refused delete says where each link sits, and how to remove it.
def test_a_refused_delete_says_whether_a_link_is_in_the_body_or_a_field(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
    blog = run(c.entity_router.create(type_="source", title="Vendor blog", body="x")).ref
    first: dict[str, object] = {"date": "2026-10-01", "derived_from": [blog]}
    sig = run(c.entity_router.create(type_="observation", title="Vendor blog post", parent="project/1", fields=first, body="x")).ref
    run(
        c.entity_router.create(
            type_="assessment",
            title="C",
            parent="project/1",
            fields={"source_lost": "fixture", "evidence": [sig]},
            body=f"Cites [[{sig}]].",
        )
    )
    with pytest.raises(AppError) as err:
        run(c.entity_router.delete(ref=sig))
    vias = sorted(as_str(link["via"]) for link in maps(err.value.details["links"]))
    assert vias == ["body", "field:evidence"]
    assert "remove" in (err.value.hint or "") and "edits" in (err.value.hint or "")
    assert "referrers" not in err.value.details


# r9 — a one-line edit quoting two words is ordinary text, not a double-escaped body.
def test_a_one_line_edit_with_double_quotes_is_accepted(c: Components) -> None:
    made = run(c.entity_router.create(type_="inbox", title="Note", body="A vendor blog is measured.\nSecond line.\n"))
    edit = BodyEdit(old_string="A vendor blog is measured.", new_string='A vendor blog is "asserted", never "measured".')
    run(c.entity_router.update(ref=made.ref, version=made.version, edits=[edit]))
    assert '"asserted"' in run(c.entity_router.read(ref=made.ref)).body
