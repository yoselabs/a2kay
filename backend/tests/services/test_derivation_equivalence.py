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

import random
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.indexes import GraphIndex
from tests._helpers import statements_field

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {
        "person": EntityType(id=IdSpec(type="slug"), name="person", file_pattern="People/{slug}/README.md", shape="container"),
        "org": EntityType(
            id=IdSpec(type="slug"),
            name="org",
            file_pattern="Orgs/{slug}/README.md",
            shape="container",
            fields=(
                FieldSpec(name="employer", type="link[person]"),
                FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="documented"),
                statements_field(),
            ),
        ),
        "note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf"),
        "decision": EntityType(id=IdSpec(type="slug"), name="decision", file_pattern="{parent_path}/decisions/{slug}.md", shape="leaf"),
        # A container that nests in one: the shape whose move carries a subtree with it.
        "project": EntityType(
            id=IdSpec(type="slug"), name="project", file_pattern="{parent_path}/projects/{slug}/README.md", shape="container"
        ),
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
        "Orgs/acme/README.md",
        (
            "---\n"
            "id: acme\n"
            "type: org\n"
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
    ("Orgs/acme/decisions/pick-a-vendor.md", "---\nid: pick-a-vendor\ntype: decision\n---\nDecided.\n"),
)


def _write(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


type _Snapshot = dict[str, Sequence[tuple[object, ...]]]


def _snapshot(store: GraphStore) -> _Snapshot:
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
    levels = sorted((n.uri, n.sensitivity_eff) for n in store.all_nodes(visibility=FULL))
    return {"nodes": nodes, "edges": edges, "props": props, "levels": levels}


def _full(vault: Path) -> _Snapshot:
    for rel, text in _FILES:
        _write(vault, rel, text)
    with GraphStore.open(":memory:") as store:
        index_vault(vault, _schemas(), store)
        return _snapshot(store)


def _incremental(vault: Path) -> _Snapshot:
    with GraphStore.open(":memory:") as store:
        for rel, text in _FILES:
            _write(vault, rel, text)
            index_vault(vault, _schemas(), store, changed_only=True)
        return _snapshot(store)


def _twice(vault: Path) -> _Snapshot:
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
    defaulted = [p for p in snap["props"] if p[0] == "kay://entity/org/acme" and p[1] == "strength"]
    assert defaulted and defaulted[0][2] == "documented", defaulted


@pytest.mark.parametrize("route", [_incremental, _twice], ids=["incremental", "twice"])
def test_every_route_to_the_same_vault_derives_the_same_graph(tmp_path: Path, route) -> None:
    expected = _full(tmp_path / "full")
    actual = route(tmp_path / "other")
    for part in ("nodes", "edges", "props", "levels"):
        assert actual[part] == expected[part], part


def test_a_batch_over_an_indexed_vault_changes_nothing_until_the_walk_ends(tmp_path: Path) -> None:
    """A reindex made of batches (``index_vault(paths=...)``, nothing skipped) is seen by readers between batches.

    Every file is already indexed and unchanged, so each batch must leave the graph as it was: a child must keep
    the container it sits in, and with it the level its container passes down, until the walk is over.
    """
    live = tmp_path / "live"
    files = [_org("acme", extra=_PRIVATE), _decision("acme", "pick"), _decision("acme", "other"), _note("a", "see [[pick]]")]
    for rel, text in files:
        _write(live, rel, text)
    with GraphStore.open(":memory:") as store:
        index_vault(live, _schemas(), store)
        expected = _snapshot(store)
        assert ("kay://entity/decision/pick", 1) in expected["levels"], "the fixture: a child of a private org is private"
        for rel, _ in files:
            index_vault(live, _schemas(), store, paths=[rel])
            assert _snapshot(store) == expected, rel


# --- a write scoped to its paths equals a full rebuild (a2kay-1mdi) ---------------------------
#
# `GraphIndex.apply` is the per-write path: it walks only the named files, and the binding
# and level steps after the walk look only at what that write could have moved. Each row
# below starts from a vault indexed whole, applies its steps one write at a time (a file
# written or removed, then `apply` for exactly that path), and must end where a fresh whole
# index of the final vault ends: nodes, edges and their targets, properties and levels.

_ORG = "---\nid: {id}\ntype: org\ntitle: {title}\n{extra}---\n{body}\n"
_NOTE = "---\nid: {id}\ntype: note\ntitle: {id}\n---\n{body}\n"
_DECISION = "---\nid: {id}\ntype: decision\n{extra}---\nDecided.\n"
_PERSON = "---\nid: {id}\ntype: person\ntitle: {title}\n---\nbody\n"


def _org(id_: str, title: str = "", extra: str = "", body: str = "") -> tuple[str, str]:
    return f"Orgs/{id_}/README.md", _ORG.format(id=id_, title=title or id_, extra=extra, body=body)


def _note(id_: str, body: str) -> tuple[str, str]:
    return f"Notes/{id_}.md", _NOTE.format(id=id_, body=body)


def _decision(org: str, id_: str, extra: str = "") -> tuple[str, str]:
    return f"Orgs/{org}/decisions/{id_}.md", _DECISION.format(id=id_, extra=extra)


def _person(id_: str, title: str = "") -> tuple[str, str]:
    return f"People/{id_}/README.md", _PERSON.format(id=id_, title=title or id_)


def _project(org: str, id_: str, title: str = "") -> tuple[str, str]:
    return f"Orgs/{org}/projects/{id_}/README.md", _PERSON.format(id=id_, title=title or id_).replace("person", "project")


_PRIVATE = "sensitivity: private\n"
_RESTRICTED = "sensitivity: restricted\n"
_GONE = None  # a step that removes the file

_SCOPED: dict[str, tuple[list[tuple[str, str]], list[tuple[str, str | None]]]] = {
    "link added": ([_note("a", "no links"), _person("robin")], [_note("a", "now [[robin]]")]),
    "link removed": ([_note("a", "see [[robin]]"), _person("robin")], [_note("a", "none")]),
    "pending binding resolved by a later page": ([_note("a", "see [[robin]]")], [_person("robin")]),
    "binding unbound when its target is removed": ([_note("a", "see [[robin]]"), _person("robin")], [("People/robin/README.md", _GONE)]),
    "a namesake makes a binding ambiguous": ([_note("a", "see [[Vale]]"), _person("robin", "Vale")], [_person("jo", "Vale")]),
    "a namesake leaving makes it bind": (
        [_note("a", "see [[Vale]]"), _person("robin", "Vale"), _person("jo", "Vale")],
        [("People/jo/README.md", _GONE)],
    ),
    "a rename moves what a link binds to": ([_note("a", "see [[Vale]]"), _person("robin", "Vale"), _person("jo")], [_person("jo", "Vale")]),
    "a container marked private passes it to its children": (
        [_org("acme"), _decision("acme", "pick"), _note("a", "plain")],
        [_org("acme", extra=_PRIVATE)],
    ),
    "a container unmarked lowers its children": (
        [_org("acme", extra=_PRIVATE), _decision("acme", "pick")],
        [_org("acme")],
    ),
    "a mark moving from private to restricted": (
        [_org("acme", extra=_PRIVATE), _decision("acme", "pick")],
        [_org("acme", extra=_RESTRICTED)],
    ),
    "a child marked above its container": ([_org("acme"), _decision("acme", "pick")], [_decision("acme", "pick", extra=_RESTRICTED)]),
    "a parent that appears after its child": (
        [_decision("acme", "pick"), _decision("acme", "other", extra=_PRIVATE)],
        [_org("acme", extra=_PRIVATE)],
    ),
    "a container removed leaves its children unmarked": (
        [_org("acme", extra=_PRIVATE), _decision("acme", "pick")],
        [("Orgs/acme/README.md", _GONE)],
    ),
    "a container removed and written again": (
        [_org("acme", extra=_PRIVATE), _decision("acme", "pick")],
        [("Orgs/acme/README.md", _GONE), _org("acme", extra=_RESTRICTED)],
    ),
    "a link into a marked container passes nothing": (
        [_org("acme", extra=_PRIVATE), _note("a", "plain")],
        [_note("a", "see [[acme]]")],
    ),
    "a name read from a child's place": (
        [_org("acme"), _org("globex"), _decision("acme", "pick"), _note("g", "see [[pick]]"), _note("pick", "a loose namesake")],
        [_decision("globex", "pick")],
    ),
    "a reference resolved by being in the same container": (
        [_org("acme"), _org("globex"), _decision("acme", "pick"), _decision("globex", "pick")],
        [_decision("acme", "mention", extra="related: '[[pick]]'\n")],
    ),
    # A namesake outside a container is out of sight until the container goes: the link, bound
    # to the one in plain sight, is ambiguous from then on.
    "a container removed makes its project a namesake of a bound link": (
        [_org("globex"), _project("globex", "p2", "Vale"), _note("n1", "x"), _person("robin", "Vale"), _note("a", "see [[Vale]]")],
        [("Orgs/globex/README.md", _GONE)],
    ),
    "a container removed, written again, hides the namesake again": (
        [_org("globex"), _project("globex", "p2", "Vale"), _person("robin", "Vale"), _note("a", "see [[Vale]]")],
        [("Orgs/globex/README.md", _GONE), _org("globex")],
    ),
    # What a node writes is read from where it sits: orphaned, it reads the names of the vault root.
    "a container removed re-reads what its child wrote": (
        [
            _org("globex", "Acme"),
            _project("globex", "p1", "Acme"),
            _project("globex", "p2"),
            (
                "Orgs/globex/projects/p2/decisions/pick.md",
                _DECISION.format(id="pick", extra="related: '[[Acme]]'\n"),
            ),
        ],
        [("Orgs/globex/projects/p2/README.md", _GONE)],
    ),
}


@pytest.mark.parametrize("name", _SCOPED)
def test_a_write_scoped_to_its_paths_derives_what_a_full_index_does(tmp_path: Path, name: str) -> None:
    initial, steps = _SCOPED[name]
    live = tmp_path / "live"
    for rel, text in initial:
        _write(live, rel, text)

    class _Source:
        schemas = _schemas()

    with GraphStore.open(":memory:") as store:
        index_vault(live, _schemas(), store)  # the first index is a whole walk
        index = GraphIndex(live, _Source(), store)
        for rel, text in steps:
            if text is None:
                (live / rel).unlink()
                index.apply(removed=[rel])
            else:
                _write(live, rel, text)
                index.apply(changed=[rel])
        incremental = _snapshot(store)

    with GraphStore.open(":memory:") as fresh:
        index_vault(live, _schemas(), fresh)
        expected = _snapshot(fresh)
    for part in ("nodes", "edges", "props", "levels"):
        assert incremental[part] == expected[part], part


# --- a random sequence of single-path writes equals a full rebuild (a2kay-1mdi) ---------------
#
# The rows above name the shapes someone thought of. This one draws writes at random from a
# small pool of fictional paths, so combinations nobody listed get tried: after every write
# the live store must equal a fresh whole index of the vault as it then stands. The pool is
# small on purpose, so the same names collide, orphan, re-parent and come back often.

_ORGS = ("acme", "globex")
_PROJECTS = ("p1", "p2")
_PEOPLE = ("robin", "jo")
_TITLES = ("Vale", "Quill", "Acme")  # titles collide, so a link by title is sometimes ambiguous


def _pool() -> list[str]:
    paths = [f"People/{p}/README.md" for p in _PEOPLE] + [f"Orgs/{o}/README.md" for o in _ORGS] + [f"Notes/n{i}.md" for i in range(3)]
    for o in _ORGS:
        paths += [f"Orgs/{o}/decisions/{o}-d{i}.md" for i in range(2)]
        for p in _PROJECTS:
            paths += [f"Orgs/{o}/projects/{o}-{p}/README.md", f"Orgs/{o}/projects/{o}-{p}/decisions/{o}-{p}-d0.md"]
    return paths


def _stem(rel: str) -> str:
    """The id a path carries: the folder of a README, else the file name."""
    parts = rel.split("/")
    return parts[-2] if parts[-1] == "README.md" else parts[-1].removesuffix(".md")


def _random_text(rng, rel: str, pool: list[str]) -> str:
    """A file for ``rel`` with a random title, mark and links (live, dangling or by title)."""
    stem = _stem(rel)
    type_ = {"People": "person", "Orgs": "org", "Notes": "note"}[rel.partition("/")[0]]
    if "/projects/" in rel:
        type_ = "project"
    if "/decisions/" in rel:
        type_ = "decision"
    front = [f"id: {stem}", f"type: {type_}"]
    if type_ in ("person", "org", "project", "note") and rng.random() < 0.6:
        front.append(f"title: {rng.choice(_TITLES)}")
    if rng.random() < 0.3:
        front.append(f"sensitivity: {rng.choice(('private', 'restricted'))}")
    targets = [_stem(p) for p in pool]
    if type_ in ("decision", "note") and rng.random() < 0.3:
        front.append(f"related: '[[{rng.choice(targets)}]]'")
    links = [f"[[{rng.choice([*targets, *_TITLES, 'ghost', 'phantom'])}]]" for _ in range(rng.choice((0, 0, 1, 2)))]
    return "---\n" + "\n".join(front) + "\n---\n" + " ".join(links) + "\n"


def _random_run(tmp_path: Path, seed: int, ops: int) -> int:
    """Run ``ops`` random writes; compare with a whole index after each. Returns how many ran."""

    rng = random.Random(seed)  # noqa: S311 — a seeded draw of test writes, not a secret
    pool = _pool()
    live = tmp_path / f"live{seed}"
    live.mkdir(parents=True)
    on_disk: set[str] = set()
    for rel in rng.sample(pool, 6):
        _write(live, rel, _random_text(rng, rel, pool))
        on_disk.add(rel)

    class _Source:
        schemas = _schemas()

    done = 0
    with GraphStore.open(":memory:") as store:
        index_vault(live, _schemas(), store)
        index = GraphIndex(live, _Source(), store)
        for step in range(ops):
            rel = rng.choice(pool)
            kind = rng.choice(("write", "write", "write", "delete", "rename"))
            if kind == "delete" and rel in on_disk:
                (live / rel).unlink()
                on_disk.discard(rel)
                index.apply(removed=[rel])
            elif kind == "rename" and rel in on_disk:
                new = rng.choice([p for p in pool if p not in on_disk] or [rel])
                if new == rel:
                    continue
                (live / rel).unlink()
                on_disk.discard(rel)
                _write(live, new, _random_text(rng, new, pool))  # the id follows the path
                on_disk.add(new)
                index.apply(changed=[new], removed=[rel])
            else:
                _write(live, rel, _random_text(rng, rel, pool))
                on_disk.add(rel)
                index.apply(changed=[rel])
            done += 1
            with GraphStore.open(":memory:") as fresh:
                index_vault(live, _schemas(), fresh)
                expected = _snapshot(fresh)
            actual = _snapshot(store)
            for part in ("nodes", "edges", "props", "levels"):
                differ = sorted(set(actual[part]) ^ set(expected[part]), key=str)
                assert actual[part] == expected[part], f"seed {seed} step {step} ({kind} {rel}): {part} {differ}"
    return done


@pytest.mark.parametrize("seed", range(8))
def test_a_random_sequence_of_writes_derives_what_a_full_index_does(tmp_path: Path, seed: int) -> None:
    assert _random_run(tmp_path, seed, ops=40) > 0


@pytest.mark.parametrize("step", ["_bind", "bind_containment", "derive_sensitivity"])
def test_a_pass_that_raises_midway_leaves_the_next_pass_to_finish_it(tmp_path: Path, step: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """What a failed pass touched is still owed to the next one, which an unrelated write must not lose."""
    live = tmp_path / "live"
    for rel, text in [_note("a", "no links"), _person("robin"), _org("acme", extra=_PRIVATE)]:
        _write(live, rel, text)

    class _Source:
        schemas = _schemas()

    with GraphStore.open(":memory:") as store:
        index_vault(live, _schemas(), store)
        index = GraphIndex(live, _Source(), store)
        real = getattr(GraphStore, step)
        failures = [RuntimeError("boom")]

        def once(self: GraphStore, *args: object, **kwargs: object) -> object:
            if failures:
                raise failures.pop()
            return real(self, *args, **kwargs)

        monkeypatch.setattr(GraphStore, step, once)
        for rel, text in [_note("a", "now [[robin]] and [[acme]]"), _decision("acme", "pick")]:
            _write(live, rel, text)
        with pytest.raises(RuntimeError, match="boom"):
            index.apply(changed=["Notes/a.md", "Orgs/acme/decisions/pick.md"])
        _write(live, *_note("b", "unrelated"))
        index.apply(changed=["Notes/b.md"])
        actual = _snapshot(store)
    with GraphStore.open(":memory:") as fresh:
        index_vault(live, _schemas(), fresh)
        expected = _snapshot(fresh)
    for part in ("nodes", "edges", "props", "levels"):
        assert actual[part] == expected[part], part
