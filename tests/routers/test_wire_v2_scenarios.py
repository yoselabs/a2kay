"""Scenarios of mcp-wire-v2's deltas that no other test owns (tasks.md 1.7).

Name addressing (mcp-surface), the create dedupe (entity-crud), `unset` and its refusal,
`find`'s edge, facet, summary, `@class`, `path` refusal and cursor binding (graph-index),
field refusals carrying the kind (self-correcting-errors).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.typed_errors import (
    AmbiguousRefError,
    IdExistsError,
    InvalidArgumentError,
    InvalidFilterError,
    NotFoundError,
    ValidationFailedError,
)
from a2kay.core.uri import ref as entity_ref
from a2kay.routers import entity as entity_module
from a2kay.wire.models import ItemRefusal
from tests._helpers import decider, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _refs(page: Any) -> list[str]:
    return [row.ref for row in page.items]


# --- name addressing ---------------------------------------------------------------------


def test_a_name_several_entities_answer_to_is_ambiguous(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="1", title="Northwind"))
    run(c.entity_router.create(type_="org", id_="2", title="Northwind"))
    with pytest.raises(AmbiguousRefError) as caught:
        run(c.graph_router.query(backlinks_of="Northwind"))
    details = caught.value.details
    assert details["argument"] == "backlinks_of"
    assert details["text"] == "Northwind"
    assert {d["ref"] for d in details["candidates"]} == {"person/1", "org/2"}


def test_a_ref_that_names_nothing_is_not_retried_as_a_name(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="project/9", body="Notes.\n"))  # a title that looks like a ref
    with pytest.raises(NotFoundError):
        run(c.entity_router.read(ref="project/9"))


# --- the create dedupe --------------------------------------------------------------------


def _inbox(c: Components, body: str = "Notes.\n") -> Any:
    return run(c.entity_router.create(type_="project", title="Call Robin about the Fabrikam quote", body=body))


def test_a_retry_after_a_timeout_makes_no_twin(c: Components) -> None:
    first = _inbox(c)
    files = sorted(p.name for p in c.layout.vault_root.rglob("*.md"))
    retry = _inbox(c)
    assert retry.ref == first.ref
    assert retry.changed is False
    assert retry.warnings[0].startswith("deduplicated:")
    assert first.ref in retry.warnings[0]
    assert _refs(run(c.graph_router.query(type_="project"))) == [first.ref]
    assert sorted(p.name for p in c.layout.vault_root.rglob("*.md")) == files, "no file was written"


def test_different_content_under_the_same_title_is_refused_as_a_twin(c: Components) -> None:
    """One kind, one parent, one title (ADR 0052): the refusal names the first and says to update it."""
    first = _inbox(c, body="One.")
    with pytest.raises(ValidationFailedError) as caught:
        _inbox(c, body="Two.")
    (finding,) = caught.value.details["findings"]
    assert (finding["check"], finding["existing"]) == ("duplicate_entity", [first.ref])
    assert "update it" in finding["reason"]


def test_a_repeat_after_the_window_is_refused_as_a_twin(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    _inbox(c)
    # The window closes: a window ending in the future holds no earlier create, so it is no retry.
    monkeypatch.setattr(entity_module, "DEDUPE_WINDOW", timedelta(minutes=-1))
    with pytest.raises(ValidationFailedError, match="duplicate_entity"):
        _inbox(c)


def test_an_explicit_id_retry_is_the_same_no_op_and_other_content_collides(c: Components) -> None:
    first = run(c.entity_router.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    retry = run(c.entity_router.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    assert (retry.ref, retry.changed) == (first.ref, False)
    with pytest.raises(IdExistsError):
        run(c.entity_router.create(type_="project", id_="7", title="Fabrikam", body="Notes.\n"))


# --- a null removes ---------------------------------------------------------------------------


def test_a_null_removes_a_field_and_add_on_a_plain_field_is_refused(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="136", title="X", fields={"status": "open", "horizon": "ongoing"}, body="Notes.\n"))
    version = run(c.entity_router.read(ref="project/136")).meta.version
    with pytest.raises(InvalidArgumentError) as caught:
        run(c.entity_router.update(ref="project/136", version=version, add={"horizon": ["bounded"]}))
    assert caught.value.details["argument"] == "add"
    out = run(c.entity_router.update(ref="project/136", version=version, fields={"status": None}))
    assert out.changed is True
    read = run(c.entity_router.read(ref="project/136"))
    assert read.title == "X"
    assert read.fields["horizon"] == "ongoing"
    assert read.fields["status"] == "scoping"  # gone from the file; the default shows


# --- find ------------------------------------------------------------------------------------


def _people_and_projects(c: Components) -> None:
    run(c.entity_router.create(type_="person", id_="12", title="Robin Vale"))
    run(
        c.entity_router.create(
            type_="project", id_="1", title="Acme", fields={"origin_party": "person/12", "status": "active"}, body="Notes.\n"
        )
    )
    run(
        c.entity_router.create(
            type_="project", id_="2", title="Fabrikam", fields={"origin_party": "person/12", "status": "active"}, body="Notes.\n"
        )
    )
    run(c.entity_router.create(type_="project", id_="3", title="Contoso", body="With [[person/12]].", fields={"status": "paused"}))


def test_edge_narrows_a_link_walk(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(backlinks_of="person/12", edge="origin_party"))
    assert set(_refs(page)) == {"project/1", "project/2"}
    assert page.total == 2
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(backlinks_of="person/12", edge="sponsor"))
    (finding,) = caught.value.details["findings"]
    assert finding["check"] == "undeclared_edge"
    assert {"origin_party", "mention"} <= set(finding["allowed"])
    with pytest.raises(InvalidArgumentError) as no_walk:
        run(c.graph_router.query(type_="project", edge="origin_party"))
    assert no_walk.value.details["argument"] == "edge"


def test_facet_counts_the_whole_match_set(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", counts=["status"], limit=1))
    assert len(page.items) == 1
    assert page.counts is not None
    assert [(v.value, v.count) for v in page.counts[0].values] == [("active", 2), ("paused", 1)]
    by_kind = run(c.graph_router.query(counts=["type"]))
    assert by_kind.counts is not None
    assert {(v.value, v.count) for v in by_kind.counts[0].values} >= {("project", 3), ("person", 1)}
    with pytest.raises(InvalidArgumentError) as caught:
        run(c.graph_router.query(type_="project", counts=["mood"]))
    assert caught.value.details["argument"] == "counts"
    assert "status" in caught.value.details["allowed"]


def test_a_link_facet_counts_by_ref(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", counts=["origin_party"]))
    assert page.counts is not None
    assert ("person/12", 2) in [(v.value, v.count) for v in page.counts[0].values]


def test_a_row_carries_its_kinds_summary_without_defaults_and_with_link_refs(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="12", title="Home", body="Notes.\n"))
    run(
        c.entity_router.create(
            type_="project", id_="13", title="Kitchen", fields={"status": "active", "part_of": "project/12"}, body="Notes.\n"
        )
    )
    rows = {row.ref: row for row in run(c.graph_router.query(type_="project")).items}
    assert rows["project/13"].summary == "status=active · part_of=project/12"
    assert rows["project/12"].summary is None  # every field it summarizes is at its default


def test_summaries_need_no_file_read(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    run(c.entity_router.create(type_="project", id_="13", title="Kitchen", fields={"status": "active"}, body="Notes.\n"))

    def refuse(*_a: object, **_k: object) -> None:
        msg = "a find opened a document"
        raise AssertionError(msg)

    monkeypatch.setattr(c.entity_store, "get", refuse)
    (row,) = run(c.graph_router.query(type_="project")).items
    assert row.summary is not None


def test_a_lifecycle_class_matches_its_values(c: Components) -> None:
    inbox = c.ontology.get("inbox") if "inbox" in c.ontology.schemas else None
    if inbox is None:  # a vault without it: install the kernel's inbox shape for this test
        c.ontology.upsert(
            EntityType(
                id=IdSpec(type="number"),
                name="inbox",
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
        run(c.entity_router.create(type_="inbox", id_=str(n), title=f"Inbox {n}", fields={"status": status}))
    assert set(_refs(run(c.graph_router.query(type_="inbox", where={"status": "@open"})))) == {"inbox/1", "inbox/2"}
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(type_="inbox", where={"status": "@live"}))
    assert caught.value.details["findings"][0]["check"] == "invalid_value"
    assert caught.value.details["findings"][0]["allowed"] == ["@open", "@done"]


@pytest.mark.parametrize(
    ("value", "refused"),
    [("@live", True), ("@robin", False)],
    ids=["a class some other kind declares", "a free value that starts with an at sign"],
)
def test_an_at_value_on_a_free_text_field_is_refused_only_when_it_names_a_class_it_lacks(c: Components, value: str, refused: bool) -> None:
    run(c.entity_router.create(type_="project", id_="1", title="Acme", fields={"status": "scoping"}, body="Notes.\n"))
    if not refused:
        assert run(c.graph_router.query(type_="project", where={"status": value})).total == 0
        return
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(type_="project", where={"status": value}))
    assert caught.value.details["findings"][0]["check"] == "invalid_value"
    assert "free text" in caught.value.details["findings"][0]["reason"]


def test_path_is_not_a_filter_nor_an_order(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="136", title="Acme", body="Notes.\n"))
    path = c.entity_store.locate(entity_ref("project", "136"))
    with pytest.raises(InvalidFilterError) as caught:
        run(c.graph_router.query(type_="project", where={"path": path}))
    assert caught.value.details["findings"][0]["check"] == "undeclared_field"
    assert caught.value.details["findings"][0]["field"] == "path"
    for order in ("path", "uri"):
        with pytest.raises(Exception, match=r"bad_order|cannot order"):
            run(c.graph_router.query(type_="project", order=order))


# --- a field refusal carries the kind -----------------------------------------------------------


def test_a_field_refusal_is_lean_and_names_where_the_whole_contract_is(c: Components) -> None:
    """a2kay-6x01.6: the cause, the fields it allows, and the one field's spec; never the kind's whole schema."""
    with pytest.raises(ValidationFailedError) as caught:
        run(c.entity_router.create(type_="project", title="Call Robin", fields={"mood": "good", "horizon": "someday"}, body="Notes.\n"))
    details = caught.value.details
    (undeclared,) = [f for f in details["findings"] if f["check"] == "undeclared_field"]
    assert undeclared["field"] == "mood"
    assert "horizon" in undeclared["allowed"]
    (horizon,) = [f for f in details["findings"] if f["check"] == "invalid_value"]
    assert horizon["spec"]["name"] == "horizon"
    assert (details["kind"], details["contract"]) == ("project", 'intro(kinds=["project"], purpose="write")')
    assert len(json.dumps(details)) < 2_000, "a refusal carries the cause, not the kind"


def test_an_id_collision_does_not_carry_the_kind(c: Components) -> None:
    run(c.entity_router.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    with pytest.raises(IdExistsError) as caught:
        run(c.entity_router.create(type_="project", id_="7", title="Other", body="Notes.\n"))
    assert "kind" not in caught.value.details


# --- find says what it left out (reads-fill-the-budget) ----------------------------------


def test_a_link_facet_value_carries_its_title(c: Components) -> None:
    _people_and_projects(c)
    page = run(c.graph_router.query(type_="project", counts=["origin_party"]))
    assert page.counts is not None
    robin = next(v for v in page.counts[0].values if v.value == "person/12")
    assert robin.title == "Robin Vale"
    status = run(c.graph_router.query(type_="project", counts=["status"]))
    assert status.counts is not None
    assert all(v.title is None for v in status.counts[0].values)


def test_a_row_names_only_the_linked_entities_that_are_hits_too(c: Components) -> None:
    """a2kay-6cwt.18: a neighbour the query did not find is one ``read`` or ``find(backlinks_of=…)`` away, not a title paid per row."""
    for n in range(2, 8):
        run(c.entity_router.create(type_="project", id_=str(n), title=f"Partner {n}", body="Notes.\n"))
    body = "Quillback rollout. " + " ".join(f"[[project/{n}]]" for n in range(2, 8))
    run(c.entity_router.create(type_="project", id_="1", title="Quillback", body=body))
    row = next(r for r in run(c.graph_router.query(text="Quillback")).items if r.ref == "project/1")
    assert row.related is None
    assert not hasattr(row, "related_more")


def test_a_linked_result_is_a_related_neighbour_before_a_child(c: Components) -> None:
    """project/1's related were its own children; the project it is confused with was not shown."""
    run(c.entity_router.create(type_="project", id_="1", title="Quillback factory", body="Notes.\n"))
    for k in range(3):
        run(
            c.entity_router.create(
                type_="decision", fields=decider(c.entity_router), parent="project/1", title=f"Quillback step {k}", body="Notes.\n"
            )
        )
    run(c.entity_router.create(type_="project", id_="79", title="Quillback pilot", body="Not [[project/1]]."))
    row = next(r for r in run(c.graph_router.query(text="Quillback")).items if r.ref == "project/1")
    assert row.related is not None
    assert row.related[0].ref == "project/79"


def test_a_summary_leaves_out_the_field_the_rows_when_already_says(c: Components) -> None:
    """a2kay-6cwt readability run 2: ``when`` 2026-07-27 beside ``summary`` "date=2026-07-27 · ..." said the date twice."""
    run(c.entity_router.create(type_="person", id_="1", title="Robin Vale", body="Notes.\n"))
    run(c.entity_router.create(type_="project", id_="12", title="Harbor", body="Notes.\n"))
    run(
        c.entity_router.create(
            type_="decision",
            title="Cache the tide tables",
            parent="project/12",
            fields={"decided_by": "person/1", "date": "2026-07-27", "source_lost": "fixture"},
            body="Notes.\n",
        )
    )
    (row,) = run(c.graph_router.query(type_="decision")).items
    assert row.when == "2026-07-27"
    assert "date=" not in (row.summary or "")
    assert "decided_by=person/1" in (row.summary or "")


def _related_before_the_match(monkeypatch: pytest.MonkeyPatch, owners: list[str]) -> None:
    """The reranker rates every related row above the one text match: the head a question's ranking produced in a2kay-e20a."""
    from a2kay.services import retrieval  # noqa: PLC0415 — only this test reaches the head

    def head(self: Any, text: str, phrasings: Any, vectors: Any, schemas: Any, *, base: Any, allowed: Any, visibility: Any) -> Any:
        related = tuple(retrieval._Match(str(retrieval.ref_to_uri(u)), "related") for u in owners)
        return (*related, *(m for m in base.matches if m.tier == "text"))

    monkeypatch.setattr(retrieval.Retrieval, "_head", head)


def test_a_small_page_carries_the_one_match_the_total_counts(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    """a2kay-e20a: total 1 beside a page of related rows only read as a miss; the match takes the last slot, in a find and a batch."""
    run(c.entity_router.create(type_="doc", id_="1", title="Quay works", body="A pilot boat and a tide gauge for the harbor.\n"))
    for n in range(2, 8):
        run(c.entity_router.create(type_="doc", id_=str(n), title=f"Harbor notes {n}", body="Moorings.\n"))
    _related_before_the_match(monkeypatch, [f"doc/{n}" for n in range(2, 8)])
    question = "pilot boat tide gauge for the harbor"
    single = run(c.graph_router.query(text=question, limit=3))
    assert single.total == 1
    assert [(r.ref, r.match) for r in single.items] == [("doc/2", "related"), ("doc/3", "related"), ("doc/1", "text")]
    batch = run(c.graph_router.query(queries=[{"text": question, "limit": 3}]))
    first = batch.results[0]
    assert not isinstance(first, ItemRefusal)
    assert [r.ref for r in first.items] == ["doc/2", "doc/3", "doc/1"]
    seen = [r.ref for r in single.items]
    page = single
    while page.next_cursor:
        page = run(c.graph_router.query(text=question, limit=3, cursor=page.next_cursor))
        seen += [r.ref for r in page.items]
    assert sorted(seen) == [f"doc/{n}" for n in range(1, 8)]
