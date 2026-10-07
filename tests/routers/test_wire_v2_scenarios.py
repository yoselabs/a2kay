"""Scenarios of mcp-wire-v2's deltas that no other test owns (tasks.md 1.7).

Name addressing (mcp-surface), the create dedupe (entity-crud), `unset` and its refusal,
`find`'s edge, facet, summary, `@class`, `path` refusal and cursor binding (graph-index),
field refusals carrying the kind (self-correcting-errors).
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.typed_errors import (
    AmbiguousRefError,
    CursorMismatchError,
    IdExistsError,
    InvalidArgumentError,
    InvalidFilterError,
    NotFoundError,
    ValidationFailedError,
)
from a2kay.core.uri import ref as entity_ref
from a2kay.routers import entity as entity_module
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def _refs(page: Any) -> list[str]:
    return [row.ref for row in page.items]


# --- name addressing ---------------------------------------------------------------------


def test_an_alias_one_entity_answers_to_is_that_entity(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="326", title="Agent skills packaging", fields={"aliases": ["R189"]}))
    read = run(c.entity_router.read(ref="r189"))
    assert read.ref == "research/326"


def test_a_name_several_entities_answer_to_is_ambiguous(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Northwind"))
    run(c.entity_router.create(type_="company", id_="2", title="Northwind"))
    with pytest.raises(AmbiguousRefError) as caught:
        run(c.graph_router.query(backlinks_of="Northwind"))
    details = caught.value.details
    assert details["argument"] == "backlinks_of"
    assert details["text"] == "Northwind"
    assert {d["ref"] for d in details["candidates"]} == {"person/1", "company/2"}


def test_a_name_nothing_answers_to_points_at_find(c: Components) -> None:
    with pytest.raises(NotFoundError) as caught:
        run(c.entity_router.read(ref="P999"))
    assert "find" in (caught.value.hint or "")


def test_a_ref_that_names_nothing_is_not_retried_as_a_name(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="project/9"))  # a title that looks like a ref
    with pytest.raises(NotFoundError):
        run(c.entity_router.read(ref="project/9"))


# --- the create dedupe --------------------------------------------------------------------


def _capture(c: Components, **more: Any) -> Any:
    return run(c.entity_router.create(type_="project", title="Call Robin about the Fabrikam quote", **more))


def test_a_retry_after_a_timeout_makes_no_twin(c: Components) -> None:
    first = _capture(c)
    files = sorted(p.name for p in c.layout.vault_root.rglob("*.md"))
    retry = _capture(c)
    assert retry.ref == first.ref
    assert retry.changed is False
    assert retry.warnings[0].startswith("deduplicated:")
    assert first.ref in retry.warnings[0]
    assert _refs(run(c.graph_router.query(type_="project"))) == [first.ref]
    assert sorted(p.name for p in c.layout.vault_root.rglob("*.md")) == files, "no file was written"


def test_different_content_is_a_different_entity(c: Components) -> None:
    first = _capture(c, body="One.")
    second = _capture(c, body="Two.")
    assert second.ref != first.ref
    assert second.changed is True


def test_a_repeat_after_the_window_is_a_new_entity(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    first = _capture(c)
    # The window closes: a window ending in the future holds no earlier create.
    monkeypatch.setattr(entity_module, "DEDUPE_WINDOW", timedelta(minutes=-1))
    again = _capture(c)
    assert again.ref != first.ref


def test_an_explicit_id_retry_is_the_same_no_op_and_other_content_collides(c: Components) -> None:
    first = run(c.entity_router.create(type_="project", id_="7", title="Acme"))
    retry = run(c.entity_router.create(type_="project", id_="7", title="Acme"))
    assert (retry.ref, retry.changed) == (first.ref, False)
    with pytest.raises(IdExistsError):
        run(c.entity_router.create(type_="project", id_="7", title="Fabrikam"))


# --- unset ----------------------------------------------------------------------------------


def test_unset_removes_a_field_and_set_plus_unset_is_refused(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="136", title="X", fields={"status": "open", "horizon": "ongoing"}))
    version = run(c.entity_router.read(ref="project/136")).meta.version
    with pytest.raises(InvalidArgumentError) as caught:
        run(c.entity_router.update(ref="project/136", version=version, fields={"horizon": "bounded"}, unset=["horizon"]))
    assert caught.value.details["argument"] == "unset"
    out = run(c.entity_router.update(ref="project/136", version=version, unset=["status"]))
    assert out.changed is True
    read = run(c.entity_router.read(ref="project/136"))
    assert read.title == "X"
    assert read.fields["horizon"] == "ongoing"
    assert "status" in (read.meta.defaulted or [])  # gone from the file; the default shows


# --- find ------------------------------------------------------------------------------------


def _people_and_projects(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="12", title="Robin Vale"))
    run(c.entity_router.create(type_="project", id_="1", title="Acme", fields={"origin": "person/12", "status": "active"}))
    run(c.entity_router.create(type_="project", id_="2", title="Fabrikam", fields={"origin": "person/12", "status": "active"}))
    run(c.entity_router.create(type_="project", id_="3", title="Contoso", body="With [[person/12]].", fields={"status": "paused"}))


def test_edge_narrows_a_link_walk(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(backlinks_of="person/12", edge="origin"))
    assert set(_refs(page)) == {"project/1", "project/2"}
    assert page.total == 2
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(backlinks_of="person/12", edge="sponsor"))
    (finding,) = caught.value.details["findings"]
    assert finding["check"] == "undeclared_edge"
    assert {"origin", "mention"} <= set(finding["allowed"])
    with pytest.raises(InvalidArgumentError) as no_walk:
        run(c.graph_router.query(type_="project", edge="origin"))
    assert no_walk.value.details["argument"] == "edge"


def test_facet_counts_the_whole_match_set(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", facet="status", limit=1))
    assert len(page.items) == 1
    assert page.facets is not None
    assert [(v.value, v.count) for v in page.facets.values] == [("active", 2), ("paused", 1)]
    by_kind = run(c.graph_router.query(facet="type"))
    assert by_kind.facets is not None
    assert {(v.value, v.count) for v in by_kind.facets.values} >= {("project", 3), ("person", 1)}
    with pytest.raises(InvalidArgumentError) as caught:
        run(c.graph_router.query(type_="project", facet="mood"))
    assert caught.value.details["argument"] == "facet"
    assert "status" in caught.value.details["allowed"]


def test_a_link_facet_counts_by_ref(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", facet="origin"))
    assert page.facets is not None
    assert ("person/12", 2) in [(v.value, v.count) for v in page.facets.values]


def test_a_row_carries_its_kinds_summary_with_defaults_and_link_refs(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="12", title="Home"))
    run(c.entity_router.create(type_="project", id_="13", title="Kitchen", fields={"status": "active", "part_of": "project/12"}))
    rows = {row.ref: row for row in run(c.graph_router.query(type_="project")).items}
    assert rows["project/13"].summary == "status=active · horizon=bounded · part_of=project/12"
    assert rows["project/12"].summary == "status=scoping · horizon=bounded"


def test_summaries_need_no_file_read(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    run(c.entity_router.create(type_="project", id_="13", title="Kitchen", fields={"status": "active"}))

    def refuse(*_a: object, **_k: object) -> None:
        msg = "a find opened a document"
        raise AssertionError(msg)

    monkeypatch.setattr(c.entity_store, "get", refuse)
    (row,) = run(c.graph_router.query(type_="project")).items
    assert row.summary is not None


def test_a_lifecycle_class_matches_its_values(c: Components) -> None:
    capture = c.ontology.get("capture") if "capture" in c.ontology.schemas else None
    if capture is None:  # the k pack: install the kernel's capture shape for this test
        c.ontology.upsert(
            EntityType(
                name="capture",
                file_pattern="Inbox/{id}-{slug}.md",
                shape="leaf",
                when_to_use="Arrived unclassified.",
                fields=(
                    FieldSpec(name="title", required=True),
                    FieldSpec(
                        name="status",
                        enum=("new", "parked", "triaged", "absorbed", "dropped"),
                        classes={"open": ("new", "parked"), "done": ("triaged", "absorbed", "dropped")},
                    ),
                ),
            )
        )
    for n, status in enumerate(("new", "parked", "triaged"), start=1):
        run(c.entity_router.create(type_="capture", id_=str(n), title=f"Capture {n}", fields={"status": status}))
    assert set(_refs(run(c.graph_router.query(type_="capture", where={"status": "@open"})))) == {"capture/1", "capture/2"}
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(type_="capture", where={"status": "@live"}))
    assert caught.value.details["findings"][0]["check"] == "invalid_value"
    assert caught.value.details["findings"][0]["allowed"] == ["@open", "@done"]


def test_path_is_not_a_filter_nor_an_order(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="136", title="Acme"))
    path = c.entity_store.locate(entity_ref("project", "136"))
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(type_="project", where={"path": path}))
    assert caught.value.details["findings"][0]["check"] == "undeclared_field"
    assert caught.value.details["findings"][0]["field"] == "path"
    for order in ("path", "uri"):
        with pytest.raises(Exception, match=r"bad_order|cannot order"):
            run(c.graph_router.query(type_="project", order=order))


def test_a_cursor_is_bound_to_its_query_text_and_facet_included(c: Components) -> None:
    for n in (1, 2, 3):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Acme {n}"))
    cursor = run(c.graph_router.query(type_="project", order="title", limit=1)).next_cursor
    assert cursor
    with pytest.raises(CursorMismatchError):
        run(c.graph_router.query(type_="project", order="-title", limit=1, cursor=cursor))
    with pytest.raises(CursorMismatchError):
        run(c.graph_router.query(type_="project", order="title", facet="status", limit=1, cursor=cursor))
    text = run(c.graph_router.query(text="Acme", limit=1))
    assert text.next_cursor
    second = run(c.graph_router.query(text="Acme", limit=1, cursor=text.next_cursor))
    assert _refs(second) != _refs(text)
    with pytest.raises(CursorMismatchError):
        run(c.graph_router.query(text="Fabrikam", limit=1, cursor=text.next_cursor))


# --- a field refusal carries the kind -----------------------------------------------------------


def test_an_undeclared_field_comes_back_with_the_kind(c: Components) -> None:
    with pytest.raises(ValidationFailedError) as caught:
        run(c.entity_router.create(type_="project", title="Call Robin", fields={"mood": "good"}))
    assert any(f["check"] == "undeclared_field" and f["field"] == "mood" for f in caught.value.details["findings"])
    kind = caught.value.details["kind"]
    intro = run(c.meta_router.intro(kind="project")).kind
    assert intro is not None
    assert kind == intro.model_dump(mode="json")


def test_an_id_collision_does_not_carry_the_kind(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="7", title="Acme"))
    with pytest.raises(IdExistsError) as caught:
        run(c.entity_router.create(type_="project", id_="7", title="Other"))
    assert "kind" not in caught.value.details


# --- find says what it left out (reads-fill-the-budget) ----------------------------------


def test_a_link_facet_value_carries_its_title(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", facet="origin"))
    assert page.facets is not None
    robin = next(v for v in page.facets.values if v.value == "person/12")
    assert robin.title == "Robin Vale"
    status = run(c.graph_router.query(type_="project", facet="status"))
    assert status.facets is not None
    assert all(v.title is None for v in status.facets.values)


def test_a_row_says_how_many_linked_entities_its_related_left_out(c: Components) -> None:
    for n in range(2, 8):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Partner {n}"))
    body = "Quillback rollout. " + " ".join(f"[[project/{n}]]" for n in range(2, 8))
    run(c.entity_router.create(type_="project", id_="1", title="Quillback", body=body))
    row = next(r for r in run(c.graph_router.query(text="Quillback")).items if r.ref == "project/1")
    assert row.related is not None
    assert len(row.related) == 3
    assert row.related_more == 3


def test_a_linked_result_is_a_related_neighbour_before_a_child(c: Components) -> None:
    """project/1's related were its own children; the project it is confused with was not shown."""
    run(c.entity_router.create(type_="project", id_="1", title="Quillback factory"))
    for k in range(3):
        run(c.entity_router.create(type_="decision", parent="project/1", title=f"Quillback step {k}"))
    run(c.entity_router.create(type_="project", id_="79", title="Quillback pilot", body="Not [[project/1]]."))
    row = next(r for r in run(c.graph_router.query(text="Quillback")).items if r.ref == "project/1")
    assert row.related is not None
    assert row.related[0].ref == "project/79"
