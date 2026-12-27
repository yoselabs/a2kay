from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.core.uri import parse
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from tests.conftest import build_vault
from tests.services.graph._indexer_helpers import _relation_schemas

if TYPE_CHECKING:
    from pathlib import Path

from tests.services.graph._indexer_helpers import _schemas, _write


def test_constitution_file_is_not_indexed(tmp_path: Path) -> None:
    """`.a2kay/constitution.md` is config prose, never a vault entity (ingestion-constitution)."""
    const = tmp_path / ".a2kay" / "constitution.md"
    const.parent.mkdir(parents=True, exist_ok=True)
    const.write_text("## statements\n\n- a rule\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.all_nodes(visibility=FULL) == []


def test_index_simple_vault_creates_nodes_and_edges(tmp_path: Path) -> None:
    _write(
        tmp_path / "Projects" / "136-a2kay" / "README.md",
        "id: '136'\nkind: project\ntitle: a2kay\ntimeline: '136'\n",
        body="See [[globex]] for context.\n",
    )
    _write(
        tmp_path / "Projects" / "136-a2kay" / "timeline.md",
        "id: '136'\nkind: timeline\n",
    )
    _write(
        tmp_path / "Projects" / "136-a2kay" / "decisions" / "0001-foundation.md",
        "id: '0001'\nkind: decision\n",
    )

    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 3
        # project resolves to itself as timeline target (we set timeline: '136')
        proj = store.get_node("kay://entity/project/136")
        assert proj is not None
        assert proj.title == "a2kay"
        # ADR captured under decisions/ — numeric id canonicalized to unpadded (ADR 0032)
        decision = store.get_node("kay://entity/decision/1")
        assert decision is not None
        # Wikilink [[globex]] is unresolved → pending
        pending = store.broken_refs()
        assert any(e.text == "globex" for e in pending)


def test_indexing_is_idempotent(tmp_path: Path) -> None:
    _write(
        tmp_path / "Notes" / "hello.md",
        "id: hello\nkind: note\n",
        body="link to [[world]]\n",
    )
    with GraphStore.open(":memory:") as store:
        first = index_vault(tmp_path, _schemas(), store)
        second = index_vault(tmp_path, _schemas(), store)
        # The invariant is the resulting state, not the upsert count: an unchanged
        # file's node is content-hash short-circuited on the second pass (perf +
        # DuckDB index-churn mitigation), so nodes_upserted correctly drops to 0.
        assert first.nodes_upserted == 1
        assert second.nodes_upserted == 0
        assert store.get_node("kay://entity/note/hello") is not None
        broken = store.broken_refs()
        assert len(broken) == 1  # only one pending edge survives


def test_resolve_pending_after_new_target_added(tmp_path: Path) -> None:
    _write(
        tmp_path / "Notes" / "a.md",
        "id: a\nkind: note\n",
        body="see [[world]]\n",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert len(store.broken_refs()) == 1

        # Add the missing target then re-index.
        _write(tmp_path / "Notes" / "world.md", "id: world\nkind: note\n")
        index_vault(tmp_path, _schemas(), store)
        assert store.get_node("kay://entity/note/world") is not None
        # After re-index, the body's [[world]] resolves directly — no longer pending.
        assert len(store.broken_refs()) == 0


def test_changed_only_promotes_inbound_pending_and_skips_unchanged(tmp_path: Path) -> None:
    """Incremental reindex (changed_only) must still bind a pre-existing pending edge to a
    newly-added target, and must leave an untouched entity's edges alone."""
    _write(tmp_path / "Notes" / "a.md", "id: a\nkind: note\n", body="see [[world]]\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert len(store.broken_refs()) == 1  # a → world is pending

        # Add the missing target and do ONLY an incremental reindex.
        _write(tmp_path / "Notes" / "world.md", "id: world\nkind: note\n")
        stats = index_vault(tmp_path, _schemas(), store, changed_only=True)
        # Only the new node was processed (a.md is unchanged → skipped).
        assert stats.nodes_upserted == 1
        assert store.get_node("kay://entity/note/world") is not None
        # The inbound pending edge from the untouched a.md is promoted to bound.
        assert len(store.broken_refs()) == 0
        bound = [e for e in store.outgoing("kay://entity/note/a") if e.target_uri == "kay://entity/note/world"]
        assert len(bound) == 1
        assert bound[0].origin == "wikilink"


def test_changed_only_promotes_a_bare_declared_relation_pending_edge(tmp_path: Path) -> None:
    """`_promote_inbound_pending` must bind waiting frontmatter_ref edges too, not
    only wikilink ones — it sources from `pending_edges()` (unfiltered), not the
    narrowed `broken_refs()` (generic-edge-extraction)."""
    schemas = _relation_schemas()
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        pending = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert pending[0].target_uri is None
        assert store.broken_refs() == []  # a bare name waiting — never reported

        # Add the missing target and do ONLY an incremental reindex.
        _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
        index_vault(tmp_path, schemas, store, changed_only=True)
        bound = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/org/acme"
        assert bound[0].origin == "frontmatter_ref"


def test_changed_only_matches_full_reindex_for_a_new_entity(tmp_path: Path) -> None:
    """A create indexed incrementally yields the same node+edge graph as a full reindex."""
    _write(tmp_path / "Notes" / "hub.md", "id: hub\nkind: note\n", body="link [[spoke]]\n")

    def _snapshot(store: GraphStore) -> tuple:
        nodes = tuple(sorted(n.uri for n in store.all_nodes(visibility=FULL)))
        edges = tuple(sorted((e.source_uri, e.target_uri, e.edge_type, e.origin) for e in store.backlinks("kay://entity/note/spoke")))
        return nodes, edges

    with GraphStore.open(":memory:") as inc, GraphStore.open(":memory:") as full:
        index_vault(tmp_path, _schemas(), inc)
        index_vault(tmp_path, _schemas(), full)
        _write(tmp_path / "Notes" / "spoke.md", "id: spoke\nkind: note\n")
        index_vault(tmp_path, _schemas(), inc, changed_only=True)
        index_vault(tmp_path, _schemas(), full)  # full re-derivation
        assert _snapshot(inc) == _snapshot(full)


def test_reindex_only_upserts_the_changed_node(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "a.md", "id: a\nkind: note\n")
    _write(tmp_path / "Notes" / "b.md", "id: b\nkind: note\n")
    with GraphStore.open(":memory:") as store:
        first = index_vault(tmp_path, _schemas(), store)
        assert first.nodes_upserted == 2

        # Only b.md changes; a.md is untouched.
        _write(tmp_path / "Notes" / "b.md", "id: b\nkind: note\ntitle: Renamed\n")
        second = index_vault(tmp_path, _schemas(), store)
        assert second.nodes_upserted == 1
        renamed = store.get_node("kay://entity/note/b")
        assert renamed is not None
        assert renamed.title == "Renamed"
        assert store.get_node("kay://entity/note/a") is not None


@pytest.mark.parametrize(
    ("rel", "text"),
    [
        pytest.param("Untitled.md", "---\nid: u\n\n---\n", id="files_outside_known_patterns_are_skipped"),  # no matching type
        pytest.param("Notes/bad.md", "---\nnot closed\n", id="unparseable_frontmatter_is_skipped"),
    ],
)
def test_a_file_that_is_no_entity_is_skipped(tmp_path: Path, rel: str, text: str) -> None:
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_text(text, encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 0


def test_distilled_overlays_are_skipped(tmp_path: Path) -> None:
    # The kernel profile-style note is indexed; its distilled overlay is not (ADR 0037).
    _write(
        tmp_path / "Notes" / "me.md",
        "id: me\nkind: note\n",
        body="kernel content\n",
    )
    _write(
        tmp_path / "Notes" / "me.distilled.md",
        "id: me-distilled\nkind: note\n",
        body="distilled overlay linking [[somewhere]]\n",
    )
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 1
        assert store.get_node("kay://entity/note/me") is not None
        assert store.get_node("kay://entity/note/me-distilled") is None
        # The overlay's wikilink never becomes a (pending) edge.
        assert not any(e.text == "somewhere" for e in store.broken_refs())


def test_top_level_archive_folder_never_yields_a_graph_node(tmp_path: Path) -> None:
    """Even a well-formed, otherwise-matching entity under `Archive/` yields no node —
    proves the skip happens in the walk, not incidentally via pattern mismatch."""
    schemas = {
        **_schemas(),
        "misc": EntityType(id=IdSpec(type="slug"), name="misc", file_pattern="Archive/{slug}.md", shape="leaf"),
    }
    _write(tmp_path / "Archive" / "plan.md", "id: plan\nkind: misc\n")
    _write(tmp_path / "Notes" / "me.md", "id: me\nkind: note\n")
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, schemas, store)
        assert stats.nodes_upserted == 1
        assert store.get_node("kay://entity/note/me") is not None
        assert store.get_node("kay://entity/misc/plan") is None


def test_an_attachment_waiting_for_its_projection_puts_its_entity_in_the_queue(tmp_path: Path) -> None:
    """ADR 0054: the projection queue is derived from the manifest — an entity holding an
    attachment whose projection is pending is listed, one whose projections are written is not."""
    pending = "attachments:\n- {name: a.pdf, media_type: application/pdf, size: 1, role: source, projection: {status: pending}}"
    done = "attachments:\n- {name: b.pdf, media_type: application/pdf, size: 1, role: source, projection: {status: done, file: b.pdf.md}}"
    _write(tmp_path / "Notes" / "pending.md", f"type: note\n{pending}", "body")
    _write(tmp_path / "Notes" / "done.md", f"type: note\n{done}", "body")
    _write(tmp_path / "Notes" / "plain.md", "type: note", "body")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.pending() == ["kay://entity/note/pending"]


def test_aliases_and_legal_name_indexed_from_frontmatter(tmp_path: Path) -> None:
    """kernel-identity: frontmatter aliases + legal_name become resolution keys."""
    _write(
        tmp_path / "Notes" / "acme.md",
        'type: note\ntitle: Acme\nlegal_name: Acme Solutions\naliases: ["Acme Co", "AC"]',
        "body",
    )
    _write(tmp_path / "Notes" / "plain.md", "type: note\ntitle: Plain", "body")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        uri = "kay://entity/note/acme"
        # every identity string resolves to the node
        for text in ("Acme", "Acme Solutions", "Acme Co", "AC"):
            assert store.resolve(text, source_type="note")[0] == uri, text
        # a note without identity fields answers to its own type/id, id and title
        assert [
            r[0]
            for r in store.connection()
            .execute("SELECT key FROM node_key WHERE node_uri = ? ORDER BY key", ["kay://entity/note/plain"])
            .fetchall()
        ] == ["Plain", "note/plain", "plain"]
        assert store.resolve("Plain", source_type="note")[0] == "kay://entity/note/plain"


def test_a_list_valued_id_falls_through_to_the_slug(tmp_path: Path) -> None:
    """`id: []` is nothing written, so identity falls to the next source.

    It used to read as *present* — `[] not in (None, "")` is True, because that is an
    equality against two literals and `[]` equals neither. `canonical_id([])` then
    returned the text `"[]"`, and the indexer minted `kay://entity/note/[]`: a URI
    a2kay's own `uri.parse` rejects, so the node it had just written was unreachable
    by every verb that resolves a URI.

    One notion of absence (AGENTS.md §2) is `lean_wire.is_empty`, and under it the
    empty list is nothing, so the slug wins as it would for a missing `id`.
    """
    _write(tmp_path / "Notes" / "alpha.md", "type: note\nid: []\ntitle: Bad")
    with GraphStore.open(":memory:") as graph:
        index_vault(tmp_path, _schemas(), graph)
        uris = [n.uri for n in graph.all_nodes(visibility=FULL)]
    assert uris == ["kay://entity/note/alpha"]
    parse(uris[0])  # the point of the fix: it round-trips


def test_a_zero_id_is_a_value_not_an_absence(tmp_path: Path) -> None:
    """`0` is falsy and present — the case that makes `if not source` the wrong fix.

    The guard rail on the guard rail: unifying these seven sites on truthiness would
    have been shorter and would have silently re-keyed every `id: 0` entity onto its
    slug.
    """
    _write(tmp_path / "Notes" / "gamma.md", "type: note\nid: 0\ntitle: Zero")
    with GraphStore.open(":memory:") as graph:
        index_vault(tmp_path, _schemas(), graph)
        uris = [n.uri for n in graph.all_nodes(visibility=FULL)]
    assert uris == ["kay://entity/note/0"]


def test_a_malformed_file_is_skipped_and_the_rest_of_the_vault_indexes(tmp_path: Path) -> None:
    """One unreadable file must not cost the whole vault (a2kay-wtj).

    The catch here was `except Exception`, written before malformed YAML had a
    typed error to catch — so it had to be broad enough for ruamel's own. Now that
    `frontmatter_io` raises `FrontmatterError`, the catch narrows to the two real
    families: a document that cannot be parsed, and a file that cannot be read
    (a binary or non-UTF-8 file carrying an .md name). Anything else is a bug and
    should surface, not be swallowed by the vault walk.
    """
    v = build_vault(tmp_path)
    v.write("Notes/good.md", "---\ntype: note\ntitle: Good\n---\nbody\n")
    v.write("Notes/bad-yaml.md", "---\ntitle: [unclosed\n---\nbody\n")
    v.write("Notes/tabbed.md", "---\na:\n\tb: 1\n---\nbody\n")
    (v.root / "Notes" / "binary.md").write_bytes(b"---\n\xff\xfe\x00bad\n---\n")
    v.reindex()
    uris = [r[0] for r in v.graph._conn.execute("SELECT uri FROM node WHERE uri LIKE '%note/%'").fetchall()]
    assert any(u.endswith("note/good") for u in uris)
    assert not any("bad-yaml" in u or "tabbed" in u or "binary" in u for u in uris)


def _work_of_one_write(tmp_path: Path, notes: int) -> int:
    """The database work (SQLite VM steps, in tens) of editing one note and creating another.

    The vault holds ``notes`` notes that each name a page nobody wrote, and as many decisions
    nested in one container. The files are read outside SQLite, so the count is the work the
    index steps after the walk do, and it does not move with the machine.
    """
    vault = tmp_path / f"v{notes}"
    _write(vault / "Projects" / "1-alpha" / "README.md", "id: '1'\nkind: project\ntitle: alpha")
    for i in range(notes):
        _write(vault / "Notes" / f"n{i}.md", f"id: n{i}\nkind: note\ntitle: n{i}", f"[[ghost{i}]] [[alpha]]")
        _write(vault / "Projects" / "1-alpha" / "decisions" / f"{i + 1:04}-d.md", f"id: '{i + 1}'\nkind: decision")
    steps = 0

    def tick() -> int:
        nonlocal steps
        steps += 1
        return 0

    with GraphStore.open(":memory:") as store:
        index_vault(vault, _schemas(), store)
        store.connection().set_progress_handler(tick, 10)
        _write(vault / "Notes" / "n3.md", "id: n3\nkind: note\ntitle: n3", "[[ghost3]] [[alpha]] edited")
        _write(vault / "Notes" / "fresh.md", "id: fresh\nkind: note\ntitle: fresh", "[[ghostfresh]]")
        index_vault(vault, _schemas(), store, changed_only=True, paths=["Notes/n3.md", "Notes/fresh.md"])
    return steps


def test_a_write_costs_the_change_not_the_vault(tmp_path: Path) -> None:
    """Binding and deriving levels after the walk look at what the write moved (a2kay-1mdi).

    Four times the vault, the same write: it did the database work of every waiting
    reference, every node and every nested node, and grew with each.
    """
    small, large = _work_of_one_write(tmp_path, 25), _work_of_one_write(tmp_path, 100)
    assert large <= small * 1.2, f"a write in a vault 4x the size did {large / small:.1f}x the database work ({small} -> {large})"
