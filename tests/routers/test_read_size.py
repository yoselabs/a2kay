"""`read` keeps its size in hand (05-read-granularity §4.1-4.2) and shows defaults (04 §4.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.sections import READ_BODY_CHARS
from a2kay.core.typed_errors import A2KayError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import LinkRow


def _router(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")


def _project(router: EntityRouter, n: int, body: str | None = None) -> str:
    return run(router.create(type_="project", id_=str(n), title=f"Project {n}", body=body)).ref


def _refs(rows: list[LinkRow], dir_: str) -> list[str | None]:
    return [r.ref for r in rows if r.dir == dir_]


# --- links ---------------------------------------------------------------------------


def test_children_are_counted_not_listed(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1)
    children = {run(router.create(type_="decision", parent="project/1", title=f"D{k}")).ref for k in range(25)}
    mention = _project(router, 2, body="Depends on [[project/1]].\n")
    out = run(router.read(ref="project/1"))
    assert _refs(out.links, "in") == [mention]
    assert not children & {r.ref for r in out.links}
    assert out.link_counts is not None
    assert out.link_counts["in:decision:contained_in"] == 25


def test_link_counts_absent_when_both_lists_are_complete(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1)
    _project(router, 2, body="See [[project/1]].\n")
    out = run(router.read(ref="project/1"))
    assert len(_refs(out.links, "in")) == 1
    assert out.link_counts is None


def test_backlinks_are_capped_at_twenty_and_counted_by_type_and_edge(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1)
    for n in range(2, 25):  # 23 mentioning projects
        _project(router, n, body="See [[project/1]].\n")
    out = run(router.read(ref="project/1"))
    backlinks = _refs(out.links, "in")
    assert len(backlinks) == 20
    assert len(set(backlinks)) == 20
    assert backlinks == sorted(r or "" for r in backlinks)
    assert out.link_counts is not None
    assert sum(v for k, v in out.link_counts.items() if k.startswith("in:project:")) == 23


def test_a_child_names_its_parent_in_ancestors_not_as_a_link(tmp_path: Path) -> None:
    router = _router(tmp_path)
    parent = _project(router, 1)
    made = run(router.create(type_="decision", parent="project/1", title="D"))
    out = run(router.read(ref=made.ref))
    assert out.ancestors[-1].ref == parent
    assert out.ancestors[-1].title == "Project 1"
    assert out.links == []
    assert out.link_counts is None


# --- body budget and sections ----------------------------------------------------------


def _long_body(sections: int = 40, per: int = 1000) -> str:
    return "# Big\n" + "".join(f"\n## Part {k}\n\n{'word ' * (per // 5)}\n" for k in range(sections))


def test_short_body_comes_back_whole_without_an_outline(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1, body="Short.\n")
    out = run(router.read(ref="project/1"))
    assert out.body == "Short.\n"
    assert out.outline is None
    assert out.meta.truncated is None


def test_long_body_is_lead_plus_outline(tmp_path: Path) -> None:
    router = _router(tmp_path)
    body = _long_body()
    assert len(body) > READ_BODY_CHARS
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1"))
    assert out.meta.truncated is True
    assert out.body.startswith("# Big")
    assert len(out.body) < 100
    assert out.outline is not None
    assert [o.id for o in out.outline][:2] == ["part-0", "part-1"]
    assert len(out.outline) == 40
    assert all(o.level == 2 and o.chars > 0 for o in out.outline)


def test_section_returns_that_section(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1, body=_long_body())
    out = run(router.read(ref="project/1", section="part-7"))
    assert out.body.startswith("## Part 7\n")
    assert "## Part 8" not in out.body
    assert out.outline is None
    assert out.meta.truncated is None


def test_a_sections_outline_names_ids_as_the_whole_body_does(tmp_path: Path) -> None:
    """`### Notes` under B is `notes-2` in the body; B's own outline must say so, not `notes`."""
    router = _router(tmp_path)
    filler = "".join(f"\n### Part {k}\n\n{'word ' * 200}\n" for k in range(30))
    body = "## A\n\n### Notes\n\nfirst notes\n\n## B\n\n### Notes\n\nsecond notes\n" + filler
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1", section="b"))
    assert out.outline is not None
    notes = next(o for o in out.outline if o.heading == "Notes")
    assert notes.id == "notes-2"
    again = run(router.read(ref="project/1", section=notes.id))
    assert "second notes" in again.body


def test_star_returns_the_whole_body(tmp_path: Path) -> None:
    router = _router(tmp_path)
    body = _long_body()
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1", section="*"))
    assert out.body.rstrip("\n") == body.rstrip("\n")
    assert out.outline is None


def test_heading_poor_body_falls_back_to_line_parts(tmp_path: Path) -> None:
    router = _router(tmp_path)
    body = "\n\n".join(f"Turn {k}: " + "word " * 60 for k in range(200)) + "\n"
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1"))
    assert out.outline is not None
    assert all(o.id.startswith("lines:") for o in out.outline)
    assert len(out.body) <= READ_BODY_CHARS
    second = run(router.read(ref="project/1", section=out.outline[1].id))
    assert second.body.startswith("Turn ")
    assert len(second.body) <= READ_BODY_CHARS


def test_unknown_section_is_refused_with_the_outline_as_hint(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1, body=_long_body())
    with pytest.raises(A2KayError) as caught:
        run(router.read(ref="project/1", section="nope"))
    assert caught.value.code == "unknown_section"
    assert caught.value.details["allowed"][:2] == ["big", "part-0"]
    assert len(caught.value.details["allowed"]) == 20
    assert caught.value.hint is not None
    assert "big" in caught.value.hint


# --- defaults ------------------------------------------------------------------------


def test_a_left_out_default_is_shown_and_marked(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1)
    out = run(router.read(ref="project/1"))
    assert out.fields["status"] == "scoping"
    assert out.fields["horizon"] == "bounded"
    assert out.meta.defaulted == ["status", "horizon"]


def test_an_authored_value_is_not_marked(tmp_path: Path) -> None:
    router = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P", fields={"status": "active", "horizon": "ongoing"}))
    out = run(router.read(ref="project/1"))
    assert out.fields["status"] == "active"
    assert out.meta.defaulted is None
