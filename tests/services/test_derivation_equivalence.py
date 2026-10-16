"""Incremental derivation equals a full rebuild — over a vault with every shape in it.

The gate `a2kay-i7v` is held to: extraction may only be restructured while this
passes. Existing tests check idempotence for one entity or one statement; this
compares the WHOLE derived state — nodes, edges, and properties — between three
routes to it, over a fixture that carries every construct the indexer derives:

  a declared relation · a bare declared-relation value · a body wikilink ·
  a forward reference (the target is written later in the walk) · a nested
  parent (contained_in by path) · a statement with evidence (an inline item
  node, and a link from it to another entity) · a field default

The three routes:

  full        one `index_vault()` over the finished vault
  incremental the same vault reached one file at a time, `changed_only=True`
  twice       `index_vault()` run twice — indexing twice equals indexing once

A property an agent cannot satisfy by coincidence: the routes differ in what they
skip, so any derivation that depends on WHEN a unit ran shows up as a difference.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from tests._helpers import statements_field

if TYPE_CHECKING:
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {
        "person": EntityType(id=IdSpec(type="slug"), name="person", file_pattern="People/{slug}/README.md", shape="container"),
        "company": EntityType(
            id=IdSpec(type="slug"),
            name="company",
            file_pattern="Companies/{slug}/README.md",
            shape="container",
            fields=(
                FieldSpec(name="employer", type="link[person]"),
                FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="documented"),
                statements_field(),
            ),
        ),
        "note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
        "decision": EntityType(id=IdSpec(type="slug"), name="decision", file_pattern="{parent_path}/decisions/{slug}.md", shape="leaf"),
    }


# Written in this order on purpose: `alpha` names `robin` and `acme` before either
# exists, so the forward references can only bind if resolution is not tied to the
# moment the referring unit was walked.
_FILES: tuple[tuple[str, str], ...] = (
    (
        "Notes/alpha.md",
        "---\nid: alpha\ntype: note\n---\nMentions [[robin]] and [[Acme Corp]] and a [[ghost]] that never exists.\n",
    ),
    (
        "Companies/acme/README.md",
        (
            "---\n"
            "id: acme\n"
            "type: company\n"
            "title: Acme Corp\n"
            "employer: robin\n"
            "statements:\n"
            "  - content: Acme employs Robin.\n"
            "    link: '[[robin]]'\n"
            "    evidence: ['[[scan]]']\n"
            "---\nBody names [[robin]].\n"
        ),
    ),
    ("People/robin/README.md", "---\nid: robin\ntype: person\ntitle: Robin\n---\nWorks at [[Acme Corp]].\n"),
    ("Notes/scan.md", "---\nid: scan\ntype: note\ntitle: scan\nstrength: documented\n---\nThe evidence.\n"),
    ("Companies/acme/decisions/pick-a-vendor.md", "---\nid: pick-a-vendor\ntype: decision\n---\nDecided.\n"),
)


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _snapshot(store: GraphStore) -> dict[str, Any]:
    """Everything derived, in a comparable shape."""
    # `str(...)` throughout: several columns are nullable, and `None` does not sort
    # against a string.
    uris = [n.uri for n in store.all_nodes(visibility=FULL)]
    nodes = sorted(tuple(str(f) for f in (n.uri, n.type, n.id, n.title, n.path, n.derived_from)) for n in store.all_nodes(visibility=FULL))
    edges = sorted(
        tuple(str(f) for f in (e.source_uri, e.edge_type, e.key, e.text, e.origin, e.target_uri))
        for uri in uris
        for e in store.outgoing(uri)
    )
    props = sorted((n.uri, k, v) for n in store.all_nodes(visibility=FULL) for k, vs in store.props_for(n.uri).items() for v in vs)
    return {"nodes": nodes, "edges": edges, "props": props}


def _full(vault: Path) -> dict[str, Any]:
    for rel, text in _FILES:
        _write(vault, rel, text)
    with GraphStore.open(":memory:") as store:
        index_vault(vault, _schemas(), store)
        return _snapshot(store)


def _incremental(vault: Path) -> dict[str, Any]:
    with GraphStore.open(":memory:") as store:
        for rel, text in _FILES:
            _write(vault, rel, text)
            index_vault(vault, _schemas(), store, changed_only=True)
        return _snapshot(store)


def _twice(vault: Path) -> dict[str, Any]:
    for rel, text in _FILES:
        _write(vault, rel, text)
    with GraphStore.open(":memory:") as store:
        index_vault(vault, _schemas(), store)
        index_vault(vault, _schemas(), store)
        return _snapshot(store)


def test_the_fixture_actually_derives_something(tmp_path: Path) -> None:
    """A guard on the other tests: three empty snapshots are also equal."""
    snap = _full(tmp_path / "v")
    assert len(snap["nodes"]) >= 6, snap["nodes"]
    edge_types = {e[1] for e in snap["edges"]}
    assert {"mention", "employer", "contained_in", "statements", "link", "evidence"} <= edge_types, edge_types
    assert ("kay://entity/note/alpha", "mention", "ghost", "ghost", "wikilink", "None") in snap["edges"], "the unresolvable link"
    defaulted = [p for p in snap["props"] if p[0] == "kay://entity/company/acme" and p[1] == "strength"]
    assert defaulted and defaulted[0][2] == "documented", defaulted


@pytest.mark.parametrize("route", [_incremental, _twice], ids=["incremental", "twice"])
def test_every_route_to_the_same_vault_derives_the_same_graph(tmp_path: Path, route) -> None:
    expected = _full(tmp_path / "full")
    actual = route(tmp_path / "other")
    for part in ("nodes", "edges", "props"):
        assert actual[part] == expected[part], part
