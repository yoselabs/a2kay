from __future__ import annotations

from pathlib import Path

from a2kay.core.schema import EntityType, FieldSpec, RelationSpec
from a2kay.services.graph_indexer import _identify_type, index_vault
from a2kay.services.graph_store import GraphStore


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
            required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
        ),
        "timeline": EntityType(
            name="timeline",
            file_pattern="{parent_path}/timeline.md",
        ),
        "adr": EntityType(
            name="adr",
            file_pattern="{parent_path}/decisions/{n:04}-{slug}.md",
        ),
        "note": EntityType(
            name="note",
            file_pattern="Notes/{slug}.md",
        ),
    }


def _write(path: Path, frontmatter: str, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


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
        "id: '0001'\nkind: adr\n",
    )

    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 3
        # project resolves to itself as timeline target (we set timeline: '136')
        proj = store.get_node("kay://entity/project/136")
        assert proj is not None
        assert proj.title == "a2kay"
        # ADR captured under decisions/ — numeric id canonicalized to unpadded (ADR 0032)
        adr = store.get_node("kay://entity/adr/1")
        assert adr is not None
        # Wikilink [[globex]] is unresolved → pending
        pending = store.broken_refs()
        assert any(e.target_name_text == "globex" for e in pending)


def test_indexing_is_idempotent(tmp_path: Path) -> None:
    _write(
        tmp_path / "Notes" / "hello.md",
        "id: hello\nkind: note\n",
        body="link to [[world]]\n",
    )
    with GraphStore.open(":memory:") as store:
        first = index_vault(tmp_path, _schemas(), store)
        second = index_vault(tmp_path, _schemas(), store)
        # Nodes are upserted both times (count reflects pass-1 scans); the
        # invariant is the resulting state, not the count.
        assert first.nodes_upserted == second.nodes_upserted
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


def test_files_outside_known_patterns_are_skipped(tmp_path: Path) -> None:
    _write(tmp_path / "Untitled.md", "id: u\n")  # no matching type
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 0


def test_unparseable_frontmatter_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "Notes").mkdir()
    (tmp_path / "Notes" / "bad.md").write_text("---\nnot closed\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, _schemas(), store)
        assert stats.nodes_upserted == 0


def test_distilled_overlays_are_skipped(tmp_path: Path) -> None:
    # The kernel profile-style note is indexed; its distilled overlay is not (ADR 0016).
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
        assert not any(e.target_name_text == "somewhere" for e in store.broken_refs())


def test_identify_type_is_deterministic_most_specific(tmp_path: Path) -> None:
    # Bug E: two patterns both match `Items/7-thing.md` and there is no deciding
    # frontmatter `type`. The more specific pattern (more literal chars) must win
    # regardless of schema registration (dict) order.
    loose = EntityType(name="loose", file_pattern="Items/{slug}.md")  # 'Items/.md' = 9 literal chars
    tight = EntityType(name="tight", file_pattern="Items/{id}-{slug}.md")  # 'Items/-.md' = 10 literal chars
    path = "Items/7-thing.md"

    for schemas in ({"loose": loose, "tight": tight}, {"tight": tight, "loose": loose}):
        result = _identify_type(path, {}, schemas)
        assert result is not None
        type_name, captures = result
        assert type_name == "tight"
        assert captures == {"id": "7", "slug": "thing"}


def test_projection_status_frontmatter_indexed_and_queryable(tmp_path: Path) -> None:
    """attachment-projection D-2 / graph-index: a note carrying frontmatter
    ``projection_status: pending`` indexes into the queryable ``projection_status``
    column, and one without it indexes as null (not projecting)."""
    _write(tmp_path / "Notes" / "pending.md", "type: note\nprojection_status: pending", "body")
    _write(tmp_path / "Notes" / "plain.md", "type: note", "body")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        rows = store.query_nodes(where={"projection_status": "pending"}, limit=50, offset=0)
        assert {n.uri for n in rows} == {"kay://entity/note/pending"}
        plain = store.get_node("kay://entity/note/plain")
        assert plain is not None
        assert plain.projection_status is None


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
        # a note without identity fields adds no keys and still resolves by title
        assert store.resolution_keys_for("kay://entity/note/plain") == []
        assert store.resolve("Plain", source_type="note")[0] == "kay://entity/note/plain"
