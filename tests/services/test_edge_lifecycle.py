"""A reference through its whole life: written, bound, unbound, rebound (edge-lifecycle).

What a link binds to is a function of the files, the ontology and the graph as it is
now — never of the order things happened in. Each test changes a TARGET (deletes it,
gives it a namesake, edits its aliases) and checks two things: the link says what a
fresh rebuild would say, and no edge names a node that is gone.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.indexes import GraphIndex

if TYPE_CHECKING:
    from pathlib import Path

ROBIN = "kay://entity/note/robin"


def _schemas() -> dict[str, EntityType]:
    return {
        "note": EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
            fields=(
                FieldSpec(name="employer", type="list[link[company]]"),
                FieldSpec(name="manager", type="link[person]"),
            ),
        ),
        "company": EntityType(id=IdSpec(type="slug"), name="company", file_pattern="Companies/{slug}.md", shape="leaf"),
        "person": EntityType(id=IdSpec(type="slug"), name="person", file_pattern="People/{slug}.md", shape="leaf"),
    }


def _write(vault: Path, rel: str, frontmatter: str, body: str = "") -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


def _edges(store: GraphStore) -> set[tuple[object, ...]]:
    return set(
        store.connection().execute("SELECT source_uri, edge_type, key, text, origin, target_uri FROM edge").fetchall(),
    )


def _targets(store: GraphStore, source: str, edge_type: str) -> list[str | None]:
    return sorted(
        (e.target_uri for e in store.outgoing(source) if e.edge_type == edge_type),
        key=lambda t: t or "",
    )


def _dangling(store: GraphStore) -> list[tuple[object, ...]]:
    return (
        store.connection()
        .execute(
            "SELECT source_uri, target_uri FROM edge WHERE target_uri IS NOT NULL AND target_uri NOT IN (SELECT uri FROM node)",
        )
        .fetchall()
    )


def _rebuilt(vault: Path) -> set[tuple[object, ...]]:
    with GraphStore.open(":memory:") as fresh:
        index_vault(vault, _schemas(), fresh)
        return _edges(fresh)


class _Vault:
    """A vault indexed incrementally, the way the write path and the watcher do it."""

    def __init__(self, root: Path, store: GraphStore) -> None:
        self.root = root
        self.store = store
        self._index = GraphIndex(root, SimpleNamespace(schemas=_schemas()), store)

    def write(self, rel: str, frontmatter: str, body: str = "") -> None:
        _write(self.root, rel, frontmatter, body)
        self._index.apply(changed=[rel])

    def delete(self, rel: str) -> None:
        (self.root / rel).unlink()
        self._index.apply(removed=[rel])

    def settled(self) -> None:
        """Incremental state equals a rebuild, and nothing points at a missing node."""
        assert _dangling(self.store) == []
        assert _edges(self.store) == _rebuilt(self.root)


def test_deleting_the_target_makes_the_link_wait(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        v.write("Notes/robin.md", "type: note\nemployer: ['[[Acme]]']", "Works at [[Acme]].")
        assert _targets(store, ROBIN, "employer") == ["kay://entity/company/acme"]

        v.delete("Companies/acme.md")

        assert _targets(store, ROBIN, "employer") == [None]
        assert _targets(store, ROBIN, "mention") == [None]
        v.settled()


def test_a_namesake_makes_a_bound_mention_ambiguous(tmp_path: Path) -> None:
    """ADR 0006: two candidates bind neither. The first binding must not survive the second."""
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        v.write("Notes/robin.md", "type: note", "Works at [[Acme]].")
        assert _targets(store, ROBIN, "mention") == ["kay://entity/company/acme"]

        v.write("People/acme.md", "type: person\ntitle: Acme")

        assert _targets(store, ROBIN, "mention") == [None]
        v.settled()


def test_removing_the_namesake_binds_the_link_again(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        v.write("People/acme.md", "type: person\ntitle: Acme")
        v.write("Notes/robin.md", "type: note", "Works at [[Acme]].")
        assert _targets(store, ROBIN, "mention") == [None]

        v.delete("People/acme.md")

        assert _targets(store, ROBIN, "mention") == ["kay://entity/company/acme"]
        v.settled()


def test_an_alias_binds_and_unbinds_with_the_target_file(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        v.write("Notes/robin.md", "type: note", "Works at [[Acme Co]].")
        assert _targets(store, ROBIN, "mention") == [None]

        v.write("Companies/acme.md", "type: company\ntitle: Acme\naliases: [Acme Co]")
        assert _targets(store, ROBIN, "mention") == ["kay://entity/company/acme"]
        v.settled()

        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        assert _targets(store, ROBIN, "mention") == [None]
        v.settled()


def test_two_spellings_of_one_target_are_two_rows_and_one_backlink(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme\naliases: [Acme Co]")
        v.write("Notes/robin.md", "type: note", "[[Acme]], also [[Acme Co]], and [[Acme]] again.")

        rows = [e for e in store.outgoing(ROBIN) if e.edge_type == "mention"]
        assert sorted(e.text for e in rows) == ["Acme", "Acme Co"]
        assert {e.target_uri for e in rows} == {"kay://entity/company/acme"}
        assert [n.uri for n in store.query_nodes(backlinks_of="kay://entity/company/acme", limit=10)] == [ROBIN]
        v.settled()


def test_the_same_key_spelled_two_ways_is_one_row(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\nid: '85'\ntitle: Acme")
        v.write("Notes/robin.md", "type: note", "See [[085]] and [[85]] and [[company/085|the firm]].")

        rows = [e for e in store.outgoing(ROBIN) if e.edge_type == "mention"]
        assert sorted(e.key for e in rows) == ["85", "company/85"]
        assert {e.target_uri for e in rows} == {"kay://entity/company/85"}
        v.settled()


def test_a_link_field_only_looks_among_the_kinds_it_takes(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        v.write("People/acme.md", "type: person\ntitle: Acme")
        v.write("Notes/robin.md", "type: note\nemployer: ['[[Acme]]']\nmanager: '[[Acme]]'", "About [[Acme]].")

        assert _targets(store, ROBIN, "employer") == ["kay://entity/company/acme"]
        assert _targets(store, ROBIN, "manager") == ["kay://entity/person/acme"]
        assert _targets(store, ROBIN, "mention") == [None]  # prose is not scoped: two candidates
        v.settled()


def test_binding_never_changes_how_a_link_was_written(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Notes/robin.md", "type: note\nemployer: ['[[Acme]]']", "At [[Acme]].")
        before = {(e.edge_type, e.key, e.text, e.origin) for e in store.outgoing(ROBIN)}
        v.write("Companies/acme.md", "type: company\ntitle: Acme")
        after = {(e.edge_type, e.key, e.text, e.origin) for e in store.outgoing(ROBIN)}
        assert after == before
        assert {e.origin for e in store.outgoing(ROBIN)} == {"wikilink"}


def test_only_an_unbound_wikilink_is_a_broken_link(tmp_path: Path) -> None:
    with GraphStore.open(":memory:") as store:
        v = _Vault(tmp_path, store)
        v.write("Notes/robin.md", "type: note\nmanager: sam-okoro", "Met [[ghost]].")
        assert [(e.edge_type, e.text) for e in store.broken_refs()] == [("mention", "ghost")]
        assert {(e.edge_type, e.origin) for e in store.pending_edges()} == {("mention", "wikilink"), ("manager", "frontmatter_ref")}
