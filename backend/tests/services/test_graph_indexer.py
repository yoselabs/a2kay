from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.core.uri import parse
from a2kay.services.graph.indexer import ids_written_twice, index_vault, type_mismatches
from a2kay.services.graph.store import GraphStore
from tests._helpers import assessment_uri, statements_field
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _keys(store: GraphStore, uri: str) -> list[str]:
    """The resolution keys indexed for ``uri``, read straight from the table."""
    return [r[0] for r in store.connection().execute("SELECT key FROM node_key WHERE node_uri = ? ORDER BY key", [uri]).fetchall()]


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            id=IdSpec(type="number"),
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        ),
        "timeline": EntityType(
            id=IdSpec(type="given"),
            name="timeline",
            file_pattern="{parent_path}/timeline.md",
            shape="leaf",
            parents=("project",),
        ),
        "decision": EntityType(
            id=IdSpec(type="number"),
            name="decision",
            file_pattern="{parent_path}/decisions/{id:04}-{slug}.md",
            shape="leaf",
            parents=("project",),
        ),
        "note": EntityType(
            id=IdSpec(type="slug"),
            name="note",
            file_pattern="Notes/{slug}.md",
            shape="leaf",
        ),
    }


def _write(path: Path, frontmatter: str, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")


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


# --- declared relations OR explicit wikilinks (generic-edge-extraction D-A) --


def _relation_schemas() -> dict[str, EntityType]:
    """A `person` kind declaring `employer` (type `org`), a plain `org`
    kind, and a plain `note` kind — the minimal shape for the declared-relation /
    bare-property / explicit-wikilink edge-rule scenarios."""
    schemas = _schemas()
    schemas["person"] = EntityType(
        id=IdSpec(type="slug"),
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="link[org]"),),
    )
    schemas["org"] = EntityType(id=IdSpec(type="slug"), name="org", file_pattern="Orgs/{slug}.md", shape="leaf")
    return schemas


@pytest.mark.parametrize(
    ("employer", "origin"),
    [
        pytest.param("acme", "frontmatter_ref", id="declared_relation_bare_value_becomes_typed_edge"),
        # explicit wikilink form is origin='wikilink' even for a declared relation.
        pytest.param("'[[acme]]'", "wikilink", id="declared_relation_authored_as_wikilink_keeps_relation_edge_type"),
    ],
)
def test_declared_relation_becomes_a_typed_edge(tmp_path: Path, employer: str, origin: str) -> None:
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "People" / "robin.md", f"id: robin\ntype: person\nemployer: {employer}\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        employer_edges = [e for e in out if e.edge_type == "employer"]
        assert len(employer_edges) == 1
        assert employer_edges[0].target_uri == "kay://entity/org/acme"
        assert employer_edges[0].origin == origin


def test_undeclared_bare_value_is_a_property_not_an_edge(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nmood: cautious\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        assert not any(e.edge_type == "mood" for e in out)
        assert out == []  # no relations declared, no org to resolve against
        rows = store.query_nodes(where={"mood": "cautious"}, limit=50)
        assert {n.id for n in rows} == {"robin"}


def test_explicit_wikilink_in_an_undeclared_field_becomes_a_references_edge(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "target.md", "id: target\nkind: note\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nsee_also: '[[target]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        refs = [e for e in out if e.edge_type == "references"]
        assert len(refs) == 1
        assert refs[0].target_uri == "kay://entity/note/target"
        assert refs[0].origin == "wikilink"


def test_declared_relation_bare_unresolved_waits_as_a_frontmatter_ref(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "employer"]
        assert len(pending) == 1
        assert pending[0].origin == "frontmatter_ref"
        assert pending[0].target_uri is None
        assert pending[0].text == "acme"
        # never reported as a broken ref (promotes on target creation instead).
        assert store.broken_refs() == []

        _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
        index_vault(tmp_path, _relation_schemas(), store)
        bound = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/org/acme"


def test_unresolved_wikilink_in_frontmatter_waits_as_a_wikilink(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nsee_also: '[[ghost]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "references"]
        assert len(pending) == 1
        assert pending[0].origin == "wikilink"
        assert pending[0].target_uri is None
        assert pending[0].text == "ghost"
        # IS reported as a broken ref.
        assert any(e.text == "ghost" for e in store.broken_refs())


def test_declared_relation_field_is_still_projected_as_a_property(tmp_path: Path) -> None:
    """generic-edge-extraction 2.4: a declared-relation field's dual node_prop
    projection is unchanged by the edge-rule rewrite."""
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        assert "acme" in store.props_for("kay://entity/person/robin").get("employer", [])


def test_list_field_declared_relation_emits_one_edge_per_wikilink_element(tmp_path: Path) -> None:
    schemas = _relation_schemas()
    schemas["person"] = EntityType(
        id=IdSpec(type="slug"),
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="list[link[org]]"),),
    )
    _write(tmp_path / "Orgs" / "acme.md", "id: acme\ntype: org\n")
    _write(tmp_path / "Orgs" / "globex.md", "id: globex\ntype: org\n")
    _write(
        tmp_path / "People" / "robin.md",
        "id: robin\ntype: person\nemployer:\n  - '[[acme]]'\n  - globex\n",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        out = {(e.target_uri, e.origin) for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"}
        assert out == {
            ("kay://entity/org/acme", "wikilink"),
            ("kay://entity/org/globex", "frontmatter_ref"),
        }


# --- inline statements (ADR 0038) ---------------------------------

_ORG_SUBJECT = "kay://entity/org/1"


def _reify_schemas() -> dict[str, EntityType]:
    """Schemas with an org kind holding statements, note targets, a doc
    evidence kind whose strength defaults to ``documented``, and a source evidence
    kind whose strength defaults to ``corroborated`` (source-and-decision-kinds)."""
    schemas = _schemas()
    schemas["org"] = EntityType(
        id=IdSpec(type="number"),
        name="org",
        file_pattern="Orgs/{id}-{slug}/README.md",
        shape="container",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title"), statements_field()),
    )
    schemas["doc"] = EntityType(
        id=IdSpec(type="slug"),
        name="doc",
        file_pattern="Docs/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="documented"),),
    )
    schemas["source"] = EntityType(
        id=IdSpec(type="slug"),
        name="source",
        file_pattern="Sources/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="strength", type="enum[asserted < corroborated < documented]", default="corroborated"),),
    )
    return schemas


def _stmt_uri(content: str, subject: str = _ORG_SUBJECT) -> str:
    return assessment_uri(subject, content)


def _org(id_: str = "1", slug: str = "acme", *, statements: str, title: str = "Acme") -> str:
    return f"id: '{id_}'\ntype: org\ntitle: {title}\n{statements}"


def test_statement_reifies_all_three_edge_kinds(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(tmp_path / "Notes" / "scan.md", "id: scan\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: employer\n    link: '[[robin]]'\n    evidence:\n      - '[[scan]]'\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        node = store.get_node(stmt)
        assert node is not None
        assert node.type == "statement"
        assert node.title == "employer"
        assert node.path is None
        assert node.derived_from == _ORG_SUBJECT
        # statements: subject → stmt, origin derived
        hs = [e for e in store.outgoing(_ORG_SUBJECT) if e.edge_type == "statements"]
        assert len(hs) == 1
        assert hs[0].target_uri == stmt
        assert hs[0].origin == "derived"
        # link: stmt → robin, evidence: stmt → scan
        out = {(e.edge_type, e.target_uri) for e in store.outgoing(stmt)}
        assert ("link", "kay://entity/note/robin") in out
        assert ("evidence", "kay://entity/note/scan") in out


def test_statement_missing_evidence_is_pending_then_promotes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: paid monthly\n    evidence:\n      - '[[future-invoice]]'\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("paid monthly")
        pending = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert len(pending) == 1
        assert pending[0].origin == "wikilink"
        assert pending[0].target_uri is None
        assert pending[0].text == "future-invoice"

        # The evidence entity later lands; a re-index resolves the evidence edge.
        _write(tmp_path / "Notes" / "future-invoice.md", "id: future-invoice\nkind: note\n")
        index_vault(tmp_path, _reify_schemas(), store)
        bound = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/note/future-invoice"


def test_bare_statement_emits_only_the_owner_edge(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: a lone claim\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("a lone claim")
        assert store.get_node(stmt) is not None
        assert store.outgoing(stmt) == []  # no link / evidence
        incoming = store.backlinks(stmt)
        assert len(incoming) == 1
        assert incoming[0].edge_type == "statements"


def test_bare_evidence_in_an_old_file_is_a_ref_never_a_broken_ref(tmp_path: Path) -> None:
    """A bare link value is refused on write (ADR 0038), but an old file may hold one.

    The reader accepts it: it is an edge authored as a ref, which binds when a target
    appears and is never reported as broken — the false-positive class
    generic-edge-extraction deleted stays deleted."""
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(
            statements=("statements:\n  - content: employer\n    evidence:\n      - quarterly report p.4\n    attributed_to: Robin Vale\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        out = {(e.edge_type, e.origin, e.text) for e in store.outgoing(stmt)}
        assert out == {("evidence", "frontmatter_ref", "quarterly report p.4"), ("attributed_to", "frontmatter_ref", "Robin Vale")}
        assert store.broken_refs() == []


def test_an_authored_id_keeps_a_statement_through_a_reword(tmp_path: Path) -> None:
    path = tmp_path / "Orgs" / "1-acme" / "README.md"
    _write(path, _org(statements="statements:\n  - id: s-turkish\n    content: Robin speaks Turkish\n"))
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        before = _statement_nodes_of(store, _ORG_SUBJECT)
        _write(path, _org(statements="statements:\n  - id: s-turkish\n    content: Robin speaks fluent Turkish\n"))
        index_vault(tmp_path, _reify_schemas(), store)
        after = _statement_nodes_of(store, _ORG_SUBJECT)
        assert after == before
        node = store.get_node(after[0])
        assert node is not None and node.title == "Robin speaks fluent Turkish"


def test_the_graph_stores_no_basis(tmp_path: Path) -> None:
    """How well an assessment is backed is its reader's to work out (ADR 0038)."""
    _write(tmp_path / "Docs" / "scan.md", "id: scan\ntype: doc\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    evidence:\n      - '[[scan]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        assert "basis" not in store.props_for(stmt)
        # What a reader needs is one hop away: the evidence and its strength.
        (edge,) = [e for e in store.outgoing(stmt) if e.edge_type == "evidence"]
        assert store.props_for(edge.target_uri or "")["strength"] == ["documented"]


def test_a_declared_link_field_is_an_edge_named_after_the_field(tmp_path: Path) -> None:
    schemas = _reify_schemas()
    schemas["note"] = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="employer", type="list[link[org]]"),),
    )
    _write(tmp_path / "Orgs" / "1-acme" / "README.md", _org(statements=""))
    _write(tmp_path / "Notes" / "robin.md", "id: robin\ntype: note\nemployer:\n  - '[[Acme]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        out = {(e.edge_type, e.target_uri, e.origin) for e in store.outgoing("kay://entity/note/robin")}
        assert ("employer", _ORG_SUBJECT, "wikilink") in out


def _statement_nodes_of(store: GraphStore, subject: str) -> list[str]:
    return [n.uri for n in store.all_nodes(visibility=FULL) if n.type == "statement" and n.derived_from == subject]


def test_removing_a_statement_sweeps_its_node_and_edges(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    two = "statements:\n  - content: first\n    link: '[[robin]]'\n  - content: second\n"
    path = tmp_path / "Orgs" / "1-acme" / "README.md"
    _write(path, _org(statements=two))
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert len(_statement_nodes_of(store, _ORG_SUBJECT)) == 2
        removed = _stmt_uri("first")
        assert store.get_node(removed) is not None

        # Drop the first statement, keep the second.
        _write(path, _org(statements="statements:\n  - content: second\n"))
        index_vault(tmp_path, _reify_schemas(), store)
        remaining = _statement_nodes_of(store, _ORG_SUBJECT)
        assert remaining == [_stmt_uri("second")]
        assert store.get_node(removed) is None
        # The removed statement's link edge is gone (no orphan edge).
        assert store.outgoing(removed) == []


def test_reindex_is_idempotent_for_statements(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )

    def _snapshot(store: GraphStore) -> tuple[set, set]:
        nodes = {n.uri for n in store.all_nodes(visibility=FULL)}
        stmt = _stmt_uri("employer")
        edges = {(e.source_uri, e.edge_type, e.target_uri) for e in store.outgoing(_ORG_SUBJECT) + store.outgoing(stmt)}
        return nodes, edges

    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        first = _snapshot(store)
        index_vault(tmp_path, _reify_schemas(), store)
        assert _snapshot(store) == first


def test_identical_content_collapses_to_one_node(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: same\n  - content: same\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _statement_nodes_of(store, _ORG_SUBJECT) == [_stmt_uri("same")]


def test_id_and_type_mismatches_skip_statement_nodes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: a claim\n"),
    )
    schemas = _reify_schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        nodes = store.all_nodes(visibility=FULL)
        assert any(n.type == "statement" for n in nodes)  # a statement node exists
        # Neither mismatch check pulls in statement nodes (no registered schema).
        assert all(n.type != "statement" for n, _, _ in ids_written_twice(nodes, schemas.get))
        assert all(n.type != "statement" for n, _, _ in type_mismatches(nodes, schemas))


def test_statement_is_reachable_by_backlinks_of_its_link_target(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # query folds backlinks: the link edge makes the statement a backlink of robin.
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50)
        assert _stmt_uri("employer") in {n.uri for n in rows}


def test_statement_attributed_to_emits_an_edge_distinct_from_evidence(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Orgs" / "1-acme" / "README.md",
        _org(statements="statements:\n  - content: employer\n    attributed_to: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # attributed_to resolves to a real edge (backlinks_of surfaces the statement)...
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50)
        assert _stmt_uri("employer") in {n.uri for n in rows}
        # ...but is attribution, not evidence.
        assert {e.edge_type for e in store.outgoing(_stmt_uri("employer"))} == {"attributed_to"}


# --- generic node properties (generic-node-properties) ----------------------


@pytest.mark.parametrize(
    ("frontmatter", "where"),
    [
        pytest.param(
            "id: n\nkind: note\ncountry: Kazakhstan\n", {"country": "Kazakhstan"}, id="scalar_frontmatter_field_becomes_queryable_property"
        ),
        pytest.param("id: n\nkind: note\ntags:\n  - alpha\n  - beta\n", {"tags": "beta"}, id="list_frontmatter_field_matches_any_member"),
    ],
)
def test_a_frontmatter_field_becomes_a_queryable_property(tmp_path: Path, frontmatter: str, where: dict[str, str]) -> None:
    _write(tmp_path / "Notes" / "n.md", frontmatter)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where=where, limit=50)} == {"n"}


def test_unquoted_yaml_dates_are_queryable_as_iso_strings(tmp_path: Path) -> None:
    """YAML loads `2026-09-01` as a date and a timestamp as a datetime; neither is dropped."""
    fm = "id: n\nkind: note\ndue: 2026-09-01\nseen: 2026-09-01T10:00:00Z\nmet: 2026-09-01T10:00:00+03:00\nhappened:\n  - 2026-01-02\n"
    _write(tmp_path / "Notes" / "n.md", fm)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where={"due": "2026-09-01"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"seen": "2026-09-01T10:00:00Z"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"met": "2026-09-01T10:00:00+03:00"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"happened": "2026-01-02"}, limit=50)} == {"n"}


def test_booleans_are_stored_lowercase_as_yaml_spells_them(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ndone: true\narchived: false\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where={"done": "true"}, limit=50)} == {"n"}
        assert {n.id for n in store.query_nodes(where={"archived": "false"}, limit=50)} == {"n"}


def test_a_bool_default_is_recorded_in_the_same_spelling_as_an_authored_bool(tmp_path: Path) -> None:
    schemas = _schemas()
    schemas["note"] = EntityType(
        id=IdSpec(type="slug"),
        name="note",
        file_pattern="Notes/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="pinned", type="bool", default=False),),
    )
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert {n.id for n in store.query_nodes(where={"pinned": "false"}, limit=50)} == {"n"}


def test_structural_fields_are_not_stored_as_properties(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ntitle: Hello\ncountry: Turkey\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        keys = set(store.props_for("kay://entity/note/n"))
        assert "country" in keys
        assert keys.isdisjoint({"id", "type", "title", "path"})


# --- field defaults (ADR 0038) ---------


@pytest.mark.parametrize(
    ("rel", "frontmatter", "strength", "id_"),
    [
        pytest.param("Docs/scan.md", "id: scan\ntype: doc\n", "documented", "scan", id="kind_default_strength_is_queryable"),
        pytest.param(
            "Sources/paper.md", "id: paper\ntype: source\n", "corroborated", "paper", id="source_kind_default_strength_is_corroborated"
        ),
    ],
)
def test_kind_default_strength_is_queryable(tmp_path: Path, rel: str, frontmatter: str, strength: str, id_: str) -> None:
    _write(tmp_path / rel, frontmatter)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        rows = store.query_nodes(where={"strength": strength}, limit=50)
        assert {n.id for n in rows} == {id_}


def test_authored_strength_overrides_default(tmp_path: Path) -> None:
    _write(tmp_path / "Docs" / "scan.md", "id: scan\ntype: doc\nstrength: corroborated\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert {n.id for n in store.query_nodes(where={"strength": "corroborated"}, limit=50)} == {"scan"}
        assert store.query_nodes(where={"strength": "documented"}, limit=50) == []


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


# --- excerpts of one record (a2kay-ptj9.8) -------------------------


def _excerpt_owner(tmp_path: Path) -> tuple[str, EntityType]:
    """A ``note`` kind holding ``excerpts: list[excerpt]``, the kernel excerpt kind expanded as a loaded ontology does."""
    from pathlib import Path as _Path  # noqa: PLC0415

    from a2kay.services.ontology_store import OntologyStore  # noqa: PLC0415

    kernel = _Path(__file__).parents[2] / "src/a2kay/bootstrap/plugins/kernel/ontology/excerpt.yml"
    (tmp_path / "excerpt.yml").write_text(kernel.read_text(encoding="utf-8"), encoding="utf-8")
    store = OntologyStore(dir_=tmp_path)
    store.load()
    kind = store.inline_kinds["excerpt"]
    spec = FieldSpec(name="excerpts", type="list[excerpt]", fields=kind.fields, item_key=kind.key)
    schema = EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf", fields=(spec,))
    return "kay://entity/note/call", schema


def test_excerpts_of_one_record_told_apart_by_at_are_distinct_nodes(tmp_path: Path) -> None:
    from a2kay.services.graph.inline_index import inline_items  # noqa: PLC0415

    record = "[[conversation/2026-01-05_10-00-00Z]]"
    owner, schema = _excerpt_owner(tmp_path)
    fm = {
        "excerpts": [
            {"record": record, "at": "20:31", "quote": "Acme sends the draft"},
            {"record": record, "at": "21:20", "quote": "Acme sends the draft by Friday"},
            {"record": record, "at": "21:20", "quote": "same position again"},
        ],
    }
    items = inline_items(owner, schema, fm)
    assert len(items) == 2  # the third repeats an at: one node
    assert len({i.uri for i in items}) == 2
    assert {i.values["at"] for i in items} == {"20:31", "21:20"}
