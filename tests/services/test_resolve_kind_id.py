"""Change 5 (id-link-format): type/id anchor resolution + bare-id ambiguity safety."""

from __future__ import annotations

from a2kay.services.graph_store import GraphStore, Node


def _store() -> GraphStore:
    store = GraphStore.open(":memory:")
    # project 152 AND research 152 collide on the bare id (the real-KB case).
    store.upsert_node(Node(uri="kay://entity/project/152", entity_type="project", id="152", title="Zephyr payments"))
    store.upsert_node(Node(uri="kay://entity/research/152", entity_type="research", id="152", title="MCP substrate"))
    store.upsert_node(Node(uri="kay://entity/project/199", entity_type="project", id="199", title="Solo"))
    return store


def test_kind_id_anchor_binds_unambiguously() -> None:
    with _store() as store:
        uri, candidates = store.resolve("research/152", source_type="unknown")
        assert uri == "kay://entity/research/152"
        assert candidates == []


def test_kind_id_anchor_ignores_display_name_and_title() -> None:
    # The anchor decides; a stale display name never changes resolution.
    with _store() as store:
        # (resolve is passed only the anchor text — group(1) — never the name)
        uri, _ = store.resolve("project/152", source_type="unknown")
        assert uri == "kay://entity/project/152"


def test_kind_id_shaped_but_missing_falls_through() -> None:
    # A valid-shaped anchor whose node does not exist (e.g. unregistered-type
    # prefix) falls through to the bare match rather than binding.
    with _store() as store:
        uri, candidates = store.resolve("note/nope", source_type="unknown")
        assert uri is None
        assert candidates == []  # no node, no title "note/nope" → pending


def test_bare_ambiguous_id_stays_pending() -> None:
    with _store() as store:
        uri, candidates = store.resolve("152", source_type="unknown")
        assert uri is None  # ambiguous → never auto-bound
        assert len(candidates) == 2


def test_bare_unambiguous_id_resolves() -> None:
    with _store() as store:
        uri, candidates = store.resolve("199", source_type="unknown")
        assert uri == "kay://entity/project/199"
        assert candidates == []


def test_zero_padded_bare_id_resolves_to_unpadded_node() -> None:
    # Node id is the canonical "199"; a padded link [[0199]] still binds it.
    with _store() as store:
        uri, candidates = store.resolve("0199", source_type="unknown")
        assert uri == "kay://entity/project/199"
        assert candidates == []


def test_zero_padded_kind_id_anchor_resolves() -> None:
    # [[research/0152]] canonicalizes to research/152.
    with _store() as store:
        uri, _ = store.resolve("research/0152", source_type="unknown")
        assert uri == "kay://entity/research/152"


def test_bare_title_with_slash_not_misread_as_anchor() -> None:
    # A title containing '/' is not a valid type/id shape (id can't hold '/'),
    # so it never gets misread as an anchor.
    with GraphStore.open(":memory:") as store:
        store.upsert_node(Node(uri="kay://entity/note/n1", entity_type="note", id="n1", title="A/B ratio"))
        uri, _ = store.resolve("A/B ratio", source_type="unknown")
        assert uri == "kay://entity/note/n1"
