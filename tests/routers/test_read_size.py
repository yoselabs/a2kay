"""`read` keeps its size in hand (05-read-granularity §4.1-4.2) and shows defaults (04 §4.4)."""

from __future__ import annotations

import asyncio
import json
import random
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from mcp.types import TextContent

from a2kay.core import sections
from a2kay.core.sections import LEAD_BYTES, READ_BYTES, wire_len
from a2kay.core.typed_errors import A2KayError
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.wire.models import EntityRead, LinkRow


def _router(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")


def _project(router: EntityRouter, n: int, body: str | None = None) -> str:
    return run(router.create(type_="project", id_=str(n), title=f"Project {n}", body=body)).ref


def _bytes(read: EntityRead) -> int:
    """What the client receives for ``read``: compact JSON, UTF-8 (pinned by the wire test below)."""
    return len(read.model_dump_json().encode())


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
    assert wire_len(body) > READ_BYTES
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1"))
    assert out.meta.truncated is True
    assert out.body.startswith("# Big\n\n## Part 0\n\nword ")
    assert wire_len(out.body) > LEAD_BYTES, "the body fills the room, not just the lead"
    assert _bytes(out) <= READ_BYTES
    assert out.outline is not None
    first = int(out.outline[0].id.removeprefix("part-"))
    assert first > 1
    assert f"## Part {first - 1}\n" in out.body
    assert [o.id for o in out.outline] == [f"part-{k}" for k in range(first, 40)]
    assert all(o.level == 2 and o.chars > 0 for o in out.outline)


def test_section_returns_that_section(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1, body=_long_body())
    out = run(router.read(ref="project/1", section="part-7"))
    assert out.body.startswith("## Part 7\n")
    assert "## Part 8" not in out.body
    assert out.outline is None
    assert out.meta.truncated is None
    assert out.section == "part-7"
    assert out.meta.version
    wire = out.model_dump(mode="json")
    assert not {"fields", "ancestors", "links", "link_counts"} & set(wire)


def test_a_sections_outline_names_ids_as_the_whole_body_does(tmp_path: Path) -> None:
    """`### Notes` under B is `notes-2` in the body; B's own outline must say so, not `notes`."""
    router = _router(tmp_path)
    filler = "".join(f"\n### Part {k}\n\n{'word ' * 200}\n" for k in range(30))
    body = "## A\n\n### Notes\n\nfirst notes\n\n## B\n" + filler + "\n### Notes\n\nsecond notes\n"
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
    assert out.section is None
    assert "fields" in out.model_dump(mode="json")


def test_heading_poor_body_falls_back_to_line_parts(tmp_path: Path) -> None:
    router = _router(tmp_path)
    body = "\n\n".join(f"Turn {k}: " + "word " * 60 for k in range(200)) + "\n"
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1"))
    assert out.outline is not None
    assert all(o.id.startswith("lines:") for o in out.outline)
    assert wire_len(out.body) > LEAD_BYTES
    assert _bytes(out) <= READ_BYTES
    second = run(router.read(ref="project/1", section=out.outline[1].id))
    assert second.body.startswith("Turn ")
    assert second.outline is None
    assert _bytes(second) <= READ_BYTES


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


# --- the whole response fits a client (read-fits-a-client) --------------------------------

_WORDS = [
    *("acme", "rollout", "pilot", "budget", "vendor", "migration", "window", "staging", "review", "owner", "risk", "sprint"),
    *("scope", "contract", "invoice", "ledger", "schema", "backlog", "release", "cutover", "rehearsal", "fallback"),
    *("metric", "baseline", "Контракт", "поставщик", "бюджет", "пилот", "релиз", "риск", "окно", "миграции"),
]


def _prose(rng: random.Random, words: int) -> str:
    return " ".join(rng.choice(_WORDS) for _ in range(words)).capitalize() + "."


def _document(seed: int = 7) -> str:
    """~7,000 words: a `---` preamble, a title, 8 chapters x 5 topics x 2 details (89 headings)."""
    rng = random.Random(seed)  # noqa: S311 — seeded fixture text, not a secret
    out = ["---", "", "# Fabrikam platform migration", "", _prose(rng, 60), ""]
    for c in range(8):
        out += [f"## Chapter {c}: {rng.choice(_WORDS)}", "", _prose(rng, 80), ""]
        for t in range(5):
            out += [f"### Topic {c}.{t}", "", _prose(rng, 60), ""]
            for d in range(2):
                out += [f"#### Detail {c}.{t}.{d}", "", _prose(rng, 40), ""]
    return "\n".join(out)


def _transcript(seed: int = 11) -> str:
    """~5,000 words of turns, no headings."""
    rng = random.Random(seed)  # noqa: S311 — seeded fixture text, not a secret
    return "\n\n".join(f"{rng.choice(['Robin Vale', 'Sam Okafor'])}: {_prose(rng, 25)}" for _ in range(200)) + "\n"


def _table(rows: int = 300) -> str:
    """One markdown table, no headings, no blank lines."""
    rng = random.Random(3)  # noqa: S311 — seeded fixture text, not a secret
    lines = ["| id | owner | note |", "| --- | --- | --- |"]
    lines += [f"| {k} | {rng.choice(['Acme', 'Contoso', 'Zephyr'])} | {_prose(rng, 20)} |" for k in range(rows)]
    return "\n".join(lines) + "\n"


def _walk(router: EntityRouter, ref: str) -> tuple[list[EntityRead], list[str]]:
    """Every read reachable from the plain read through outline ids, and the bodies of the
    reads that came back whole."""
    first = run(router.read(ref=ref))
    reads: list[EntityRead] = [first]
    leaves: list[str] = []
    queue = [o.id for o in first.outline or []]
    seen: set[str] = set()
    while queue:
        id_ = queue.pop(0)
        if id_ in seen:
            continue
        seen.add(id_)
        got = run(router.read(ref=ref, section=id_))
        reads.append(got)
        if got.outline is None:
            leaves.append(got.body)
        else:
            queue += [o.id for o in got.outline]
    return reads, leaves


_LONG = pytest.mark.parametrize("make", [_document, _transcript, _table], ids=["headed", "no-headings", "one-table"])


@_LONG
def test_a_long_body_reads_within_the_budget_with_a_real_lead(tmp_path: Path, make: Callable[[], str]) -> None:
    router = _router(tmp_path)
    body = make()
    assert wire_len(body) > 3 * READ_BYTES
    _project(router, 1, body=body)
    out = run(router.read(ref="project/1"))
    assert out.meta.truncated is True
    assert _bytes(out) <= READ_BYTES
    assert out.body.strip()
    assert not out.body.startswith("---")
    assert any(line.strip() and not line.startswith("#") for line in out.body.splitlines())  # prose, not a bare title
    assert out.body in body


@_LONG
def test_every_part_of_a_long_body_is_reachable_and_every_read_fits(tmp_path: Path, make: Callable[[], str]) -> None:
    router = _router(tmp_path)
    body = make()
    _project(router, 1, body=body)
    reads, leaves = _walk(router, "project/1")
    leaves.append(reads[0].body)  # the lead shows the title of a body that is one heading over all
    assert all(_bytes(r) <= READ_BYTES for r in reads), max(_bytes(r) for r in reads)
    assert all(r.section is not None for r in reads[1:])
    for row in sections.outline(body):
        line = f"{'#' * row.level} {row.heading}\n"
        assert any(line in leaf for leaf in leaves), f"{row.id} is not reachable"
    # nothing is lost between the pieces: every line with text came back somewhere
    shown = "".join(leaves)
    assert all(line in shown for line in body.splitlines() if line.strip() and line != "---")


def test_a_section_read_is_lean(tmp_path: Path) -> None:
    router = _router(tmp_path)
    _project(router, 1, body=_document())
    for n in range(2, 6):
        _project(router, n, body="See [[project/1]].\n")
    plain = run(router.read(ref="project/1"))
    assert plain.outline is not None
    chapter = plain.outline[0].id
    out = run(router.read(ref="project/1", section=chapter))
    wire = out.model_dump(mode="json")
    assert set(wire) <= {"ref", "type", "id", "title", "sensitivity", "section", "meta", "body", "outline"}
    assert wire["section"] == chapter
    assert wire["meta"]["version"] == plain.meta.version
    assert _bytes(out) <= READ_BYTES


def test_the_budget_counts_fields_and_links_not_only_the_body(tmp_path: Path) -> None:
    """A body that alone fits is still cut when the links around it push the read over."""
    router = _router(tmp_path)
    rng = random.Random(5)  # noqa: S311 — seeded fixture text, not a secret
    body = "\n\n".join(f"## Part {k}\n\n{_prose(rng, 40)}" for k in range(25)) + "\n"
    assert 8_000 < wire_len(body) < READ_BYTES - 1_000
    _project(router, 1, body=body)
    for n in range(2, 24):
        title = f"Contoso subsidiary programme {n} " + "x" * 120
        run(router.create(type_="project", id_=str(n), title=title, body="See [[project/1]].\n"))
    out = run(router.read(ref="project/1"))
    assert len(out.links) == 20
    assert out.meta.truncated is True
    assert _bytes(out) <= READ_BYTES
    whole = run(router.read(ref="project/1", section="*"))
    assert _bytes(whole) > READ_BYTES


def test_the_bytes_the_client_receives_are_what_the_budget_counts(tmp_path: Path) -> None:
    c = init_and_build("wire-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", id_="1", title="Проект Contoso", body=_document()))
    server = fastmcp_server_from_components(c)

    async def call(args: dict[str, str]) -> str:
        async with Client(server) as client:
            result = await client.call_tool("read", args)
        block = result.content[0]
        assert isinstance(block, TextContent)
        return block.text

    raw = asyncio.run(call({"ref": "project/1"}))
    model = run(c.entity_router.read(ref="project/1"))
    assert len(raw.encode()) == _bytes(model)
    assert len(raw.encode()) <= READ_BYTES
    first = json.loads(raw)["outline"][0]["id"]
    section = json.loads(asyncio.run(call({"ref": "project/1", "section": first})))
    assert section["section"] == first
    assert "fields" not in section


def test_a_big_extra_no_longer_crowds_out_the_body(tmp_path: Path) -> None:
    """A 10 KB `extra` (an import blob) used to leave the body a sliver; it now waits for `*`."""
    router = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P", fields={"extra": {"blob": "x" * 10_000}}, body=_document()))
    out = run(router.read(ref="project/1"))
    assert "extra" not in out.fields
    assert out.meta.truncated is True
    assert wire_len(out.body) > LEAD_BYTES
    assert _bytes(out) <= READ_BYTES


# --- every link group keeps a share; extra waits for `*` (reads-fill-the-budget) --------


def test_every_link_group_keeps_a_share_of_the_twenty_rows(tmp_path: Path) -> None:
    """A→Z by edge let `about` fill all twenty rows and hid every `depends_on` link."""
    router = _router(tmp_path)
    projects = [_project(router, n) for n in range(1, 23)]
    claims = [run(router.create(type_="claim", title=f"Premise {n}")).ref for n in range(22)]
    made = run(router.create(type_="claim", title="The case", fields={"about": projects, "depends_on": claims}))
    out = run(router.read(ref=made.ref))
    edges = [r.edge for r in out.links]
    assert len(out.links) == 20
    assert "about" in edges
    assert "depends_on" in edges
    assert out.link_counts is not None


def test_an_incoming_mention_is_not_hidden_by_outgoing_ones(tmp_path: Path) -> None:
    """Outgoing mentions are in the body already; the incoming one is only in `links`."""
    router = _router(tmp_path)
    targets = [_project(router, n) for n in range(10, 35)]
    body = "".join(f"See [[{t}]].\n" for t in targets)
    _project(router, 1, body=body)
    confused = _project(router, 2, body="Not to be confused with [[project/1]].\n")
    out = run(router.read(ref="project/1"))
    assert confused in _refs(out.links, "in")


def test_extra_is_left_out_of_a_plain_read_and_named(tmp_path: Path) -> None:
    router = _router(tmp_path)
    made = run(router.create(type_="project", id_="1", title="Project 1", fields={"extra": {"k_source": "Projects/001-x"}}))
    plain = run(router.read(ref=made.ref))
    assert "extra" not in plain.fields
    assert plain.omitted_fields == ["extra"]
    whole = run(router.read(ref=made.ref, section="*"))
    assert whole.fields["extra"] == {"k_source": "Projects/001-x"}
    assert whole.omitted_fields is None
