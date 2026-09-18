from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, FieldSpec, RelationSpec
from a2kay.core.uri import parse, statement_uri
from a2kay.services.graph_indexer import _identify_type, _iter_md_files, id_mismatches, index_vault, iter_indexable, type_mismatches
from a2kay.services.graph_store import GraphStore
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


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
        "decision": EntityType(
            name="decision",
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


def test_constitution_file_is_not_indexed(tmp_path: Path) -> None:
    """`.a2kay/constitution.md` is config prose, never a vault entity (ingestion-constitution)."""
    const = tmp_path / ".a2kay" / "constitution.md"
    const.parent.mkdir(parents=True, exist_ok=True)
    const.write_text("## statements\n\n- a rule\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert store.all_nodes() == []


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
    """`_promote_inbound_pending` must promote authored='ref' pending edges too, not
    only wikilink ones — it sources from `pending_edges()` (unfiltered), not the
    narrowed `broken_refs()` (generic-edge-extraction)."""
    schemas = _relation_schemas()
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        pending = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert pending[0].origin == "pending"
        assert store.broken_refs() == []  # authored='ref' — never reported

        # Add the missing target and do ONLY an incremental reindex.
        _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
        index_vault(tmp_path, schemas, store, changed_only=True)
        bound = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/company/acme"
        assert bound[0].origin == "frontmatter_ref"


def test_changed_only_matches_full_reindex_for_a_new_entity(tmp_path: Path) -> None:
    """A create indexed incrementally yields the same node+edge graph as a full reindex."""
    _write(tmp_path / "Notes" / "hub.md", "id: hub\nkind: note\n", body="link [[spoke]]\n")

    def _snapshot(store: GraphStore) -> tuple:
        nodes = tuple(sorted(n.uri for n in store.all_nodes()))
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
        assert store.get_node("kay://entity/note/b").title == "Renamed"
        assert store.get_node("kay://entity/note/a") is not None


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


def test_shared_walk_skips_top_level_archive_but_indexes_deep_archive_named_folder(tmp_path: Path) -> None:
    """D7: the shared walk excludes vault-root `Archive/` only (not a deeper `.../archive/...`)."""
    _write(tmp_path / "Archive" / "legacy" / "plan.md", "id: plan\nkind: note\n")
    _write(tmp_path / "Researches" / "159" / "archive" / "appendix.md", "id: appendix\nkind: note\n")
    _write(tmp_path / "Notes" / "me.md", "id: me\nkind: note\n")

    walked = {str(p.relative_to(tmp_path)) for p in _iter_md_files(tmp_path)}
    assert "Archive/legacy/plan.md" not in walked
    assert "Researches/159/archive/appendix.md" in walked
    assert "Notes/me.md" in walked
    # graph + search build from the same walk (D7 — one shared skip point)
    assert walked == {str(p.relative_to(tmp_path)) for p in iter_indexable(tmp_path)}


def test_top_level_archive_folder_never_yields_a_graph_node(tmp_path: Path) -> None:
    """Even a well-formed, otherwise-matching entity under `Archive/` yields no node —
    proves the skip happens in the walk, not incidentally via pattern mismatch."""
    schemas = {**_schemas(), "misc": EntityType(name="misc", file_pattern="Archive/{slug}.md")}
    _write(tmp_path / "Archive" / "plan.md", "id: plan\nkind: misc\n")
    _write(tmp_path / "Notes" / "me.md", "id: me\nkind: note\n")
    with GraphStore.open(":memory:") as store:
        stats = index_vault(tmp_path, schemas, store)
        assert stats.nodes_upserted == 1
        assert store.get_node("kay://entity/note/me") is not None
        assert store.get_node("kay://entity/misc/plan") is None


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


# --- declared relations OR explicit wikilinks (generic-edge-extraction D-A) --


def _relation_schemas() -> dict[str, EntityType]:
    """A `person` kind declaring `employer` (type `company`), a plain `company`
    kind, and a plain `note` kind — the minimal shape for the declared-relation /
    bare-property / explicit-wikilink edge-rule scenarios."""
    schemas = _schemas()
    schemas["person"] = EntityType(
        name="person",
        file_pattern="People/{slug}.md",
        allowed_relations=(RelationSpec(name="employer", type_="company", cardinality="0..1"),),
    )
    schemas["company"] = EntityType(name="company", file_pattern="Companies/{slug}.md")
    return schemas


def test_declared_relation_bare_value_becomes_typed_edge(tmp_path: Path) -> None:
    _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        employer_edges = [e for e in out if e.edge_type == "employer"]
        assert len(employer_edges) == 1
        assert employer_edges[0].target_uri == "kay://entity/company/acme"
        assert employer_edges[0].origin == "frontmatter_ref"


def test_undeclared_bare_value_is_a_property_not_an_edge(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nmood: cautious\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        assert not any(e.edge_type == "mood" for e in out)
        assert out == []  # no relations declared, no company to resolve against
        rows = store.query_nodes(where={"mood": "cautious"}, limit=50, offset=0)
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


def test_declared_relation_authored_as_wikilink_keeps_relation_edge_type(tmp_path: Path) -> None:
    _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: '[[acme]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        employer_edges = [e for e in out if e.edge_type == "employer"]
        assert len(employer_edges) == 1
        assert employer_edges[0].target_uri == "kay://entity/company/acme"
        # explicit wikilink form is origin='wikilink' even for a declared relation.
        assert employer_edges[0].origin == "wikilink"


def test_declared_relation_bare_unresolved_is_pending_and_authored_ref(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "employer"]
        assert len(pending) == 1
        assert pending[0].origin == "pending"
        assert pending[0].target_uri is None
        assert pending[0].target_name_text == "acme"
        assert pending[0].authored == "ref"
        # never reported as a broken ref (promotes on target creation instead).
        assert store.broken_refs() == []

        _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
        index_vault(tmp_path, _relation_schemas(), store)
        bound = [e for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/company/acme"


def test_unresolved_wikilink_in_frontmatter_is_pending_and_authored_wikilink(tmp_path: Path) -> None:
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nsee_also: '[[ghost]]'\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        out = store.outgoing("kay://entity/person/robin")
        pending = [e for e in out if e.edge_type == "references"]
        assert len(pending) == 1
        assert pending[0].origin == "pending"
        assert pending[0].authored == "wikilink"
        assert pending[0].target_name_text == "ghost"
        # IS reported as a broken ref.
        assert any(e.target_name_text == "ghost" for e in store.broken_refs())


def test_declared_relation_field_is_still_projected_as_a_property(tmp_path: Path) -> None:
    """generic-edge-extraction 2.4: a declared-relation field's dual node_prop
    projection is unchanged by the edge-rule rewrite."""
    _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
    _write(tmp_path / "People" / "robin.md", "id: robin\ntype: person\nemployer: acme\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _relation_schemas(), store)
        assert ("employer", "acme") in store.props_for("kay://entity/person/robin")


def test_list_field_declared_relation_emits_one_edge_per_wikilink_element(tmp_path: Path) -> None:
    schemas = _relation_schemas()
    schemas["person"] = EntityType(
        name="person",
        file_pattern="People/{slug}.md",
        allowed_relations=(RelationSpec(name="employer", type_="company", cardinality="0..n"),),
    )
    _write(tmp_path / "Companies" / "acme.md", "id: acme\ntype: company\n")
    _write(tmp_path / "Companies" / "globex.md", "id: globex\ntype: company\n")
    _write(
        tmp_path / "People" / "robin.md",
        "id: robin\ntype: person\nemployer:\n  - '[[acme]]'\n  - globex\n",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        out = {(e.target_uri, e.origin) for e in store.outgoing("kay://entity/person/robin") if e.edge_type == "employer"}
        assert out == {
            ("kay://entity/company/acme", "wikilink"),
            ("kay://entity/company/globex", "frontmatter_ref"),
        }


# --- statement reification (reify-statements) ---------------------------------

_COMPANY_SUBJECT = "kay://entity/company/1"


def _reify_schemas() -> dict[str, EntityType]:
    """Schemas with a statement-supporting company kind, note targets, an artifact
    evidence kind that defaults to ``documented`` strength, and a source evidence
    kind that defaults to ``corroborated`` strength (source-and-decision-kinds)."""
    schemas = _schemas()
    schemas["company"] = EntityType(
        name="company",
        file_pattern="Companies/{id}-{slug}/README.md",
        fields=(FieldSpec(name="id", required=True), FieldSpec(name="title")),
        supports_statements=True,
    )
    schemas["artifact"] = EntityType(
        name="artifact",
        file_pattern="Artifacts/{slug}.md",
        fields=(FieldSpec(name="strength"),),
        default_strength="documented",
    )
    schemas["source"] = EntityType(
        name="source",
        file_pattern="Sources/{slug}.md",
        fields=(FieldSpec(name="strength"),),
        default_strength="corroborated",
    )
    return schemas


def _basis_of(store: GraphStore, content: str) -> str | None:
    return dict(store.props_for(_stmt_uri(content))).get("basis")


def _stmt_uri(content: str, subject: str = _COMPANY_SUBJECT) -> str:
    return statement_uri(subject, content)


def _company(id_: str = "1", slug: str = "acme", *, statements: str, title: str = "Acme") -> str:
    return f"id: '{id_}'\ntype: company\ntitle: {title}\n{statements}"


def test_statement_reifies_all_three_edge_kinds(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(tmp_path / "Notes" / "scan.md", "id: scan\nkind: note\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(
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
        assert node.derived_from == _COMPANY_SUBJECT
        # has_statement subject → stmt, origin derived
        hs = [e for e in store.outgoing(_COMPANY_SUBJECT) if e.edge_type == "has_statement"]
        assert len(hs) == 1
        assert hs[0].target_uri == stmt
        assert hs[0].origin == "derived"
        # about stmt → robin, supported_by stmt → scan
        out = {(e.edge_type, e.target_uri) for e in store.outgoing(stmt)}
        assert ("about", "kay://entity/note/robin") in out
        assert ("supported_by", "kay://entity/note/scan") in out


def test_statement_missing_evidence_is_pending_then_promotes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(
            statements=("statements:\n  - content: paid monthly\n    evidence:\n      - '[[future-invoice]]'\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("paid monthly")
        pending = [e for e in store.outgoing(stmt) if e.edge_type == "supported_by"]
        assert len(pending) == 1
        assert pending[0].origin == "pending"
        assert pending[0].target_uri is None
        assert pending[0].target_name_text == "future-invoice"

        # The evidence entity later lands; a re-index resolves the supported_by edge.
        _write(tmp_path / "Notes" / "future-invoice.md", "id: future-invoice\nkind: note\n")
        index_vault(tmp_path, _reify_schemas(), store)
        bound = [e for e in store.outgoing(stmt) if e.edge_type == "supported_by"]
        assert len(bound) == 1
        assert bound[0].target_uri == "kay://entity/note/future-invoice"


def test_bare_statement_emits_only_has_statement(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: a lone claim\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("a lone claim")
        assert store.get_node(stmt) is not None
        assert store.outgoing(stmt) == []  # no about / supported_by
        incoming = store.backlinks(stmt)
        assert len(incoming) == 1
        assert incoming[0].edge_type == "has_statement"


def test_bare_evidence_and_attributed_to_are_never_broken_refs(tmp_path: Path) -> None:
    """generic-edge-extraction MODIFIED "Broken refs": a bare (non-wikilink) evidence
    string or attributed_to name is a statement property, not an edge, so it can never
    surface in broken_refs — the false-positive class the change deletes."""
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(
            statements=("statements:\n  - content: employer\n    evidence:\n      - quarterly report p.4\n    attributed_to: Robin Vale\n"),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        stmt = _stmt_uri("employer")
        assert store.outgoing(stmt) == []  # no about / supported_by / attributed_to
        assert store.broken_refs() == []


def _statement_nodes_of(store: GraphStore, subject: str) -> list[str]:
    return [n.uri for n in store.all_nodes() if n.type == "statement" and n.derived_from == subject]


def test_removing_a_statement_sweeps_its_node_and_edges(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    two = "statements:\n  - content: first\n    link: '[[robin]]'\n  - content: second\n"
    path = tmp_path / "Companies" / "1-acme" / "README.md"
    _write(path, _company(statements=two))
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert len(_statement_nodes_of(store, _COMPANY_SUBJECT)) == 2
        removed = _stmt_uri("first")
        assert store.get_node(removed) is not None

        # Drop the first statement, keep the second.
        _write(path, _company(statements="statements:\n  - content: second\n"))
        index_vault(tmp_path, _reify_schemas(), store)
        remaining = _statement_nodes_of(store, _COMPANY_SUBJECT)
        assert remaining == [_stmt_uri("second")]
        assert store.get_node(removed) is None
        # The removed statement's about edge is gone (no orphan edge).
        assert store.outgoing(removed) == []


def test_reindex_is_idempotent_for_statements(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )

    def _snapshot(store: GraphStore) -> tuple[set, set]:
        nodes = {n.uri for n in store.all_nodes()}
        stmt = _stmt_uri("employer")
        edges = {(e.source_uri, e.edge_type, e.target_uri) for e in store.outgoing(_COMPANY_SUBJECT) + store.outgoing(stmt)}
        return nodes, edges

    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        first = _snapshot(store)
        index_vault(tmp_path, _reify_schemas(), store)
        assert _snapshot(store) == first


def test_identical_content_collapses_to_one_node(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: same\n  - content: same\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _statement_nodes_of(store, _COMPANY_SUBJECT) == [_stmt_uri("same")]


def test_id_and_type_mismatches_skip_statement_nodes(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: a claim\n"),
    )
    schemas = _reify_schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        nodes = store.all_nodes()
        assert any(n.type == "statement" for n in nodes)  # a statement node exists
        # Neither mismatch check pulls in statement nodes (no registered schema).
        assert all(n.type != "statement" for n, _, _ in id_mismatches(nodes, schemas.get, tmp_path))
        assert all(n.type != "statement" for n, _, _ in type_mismatches(nodes, schemas, tmp_path))


def test_statement_is_reachable_by_backlinks_of_its_about_target(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    link: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # query folds backlinks: the about edge makes the statement a backlink of robin.
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50, offset=0)
        assert _stmt_uri("employer") in {n.uri for n in rows}


def test_statement_attributed_to_emits_an_edge_distinct_from_evidence(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "robin.md", "id: robin\nkind: note\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    attributed_to: '[[robin]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        # attributed_to resolves to a real edge (backlinks_of surfaces the statement)...
        rows = store.query_nodes(backlinks_of="kay://entity/note/robin", limit=50, offset=0)
        assert _stmt_uri("employer") in {n.uri for n in rows}
        # ...but is attribution, not evidence: it never feeds the basis ladder.
        assert _basis_of(store, "employer") == "asserted"


# --- generic node properties (generic-node-properties) ----------------------


def test_scalar_frontmatter_field_becomes_queryable_property(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ncountry: Kazakhstan\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        rows = store.query_nodes(where={"country": "Kazakhstan"}, limit=50, offset=0)
        assert {n.id for n in rows} == {"n"}


def test_list_frontmatter_field_matches_any_member(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ntags:\n  - alpha\n  - beta\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        assert {n.id for n in store.query_nodes(where={"tags": "beta"}, limit=50, offset=0)} == {"n"}


def test_structural_fields_are_not_stored_as_properties(tmp_path: Path) -> None:
    _write(tmp_path / "Notes" / "n.md", "id: n\nkind: note\ntitle: Hello\ncountry: Turkey\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _schemas(), store)
        keys = {k for k, _ in store.props_for("kay://entity/note/n")}
        assert "country" in keys
        assert keys.isdisjoint({"id", "type", "title", "path"})


# --- evidence strength + derived basis (evidence-strength-and-basis) ---------


def test_kind_default_strength_is_queryable(tmp_path: Path) -> None:
    _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        rows = store.query_nodes(where={"strength": "documented"}, limit=50, offset=0)
        assert {n.id for n in rows} == {"scan"}


def test_authored_strength_overrides_default(tmp_path: Path) -> None:
    _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\nstrength: corroborated\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert {n.id for n in store.query_nodes(where={"strength": "corroborated"}, limit=50, offset=0)} == {"scan"}
        assert store.query_nodes(where={"strength": "documented"}, limit=50, offset=0) == []


def test_documented_evidence_yields_documented_basis(tmp_path: Path) -> None:
    _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[scan]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "documented"


def test_strongest_evidence_wins(tmp_path: Path) -> None:
    _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\n")  # documented (default)
    _write(tmp_path / "Artifacts" / "hearsay.md", "id: hearsay\ntype: artifact\nstrength: corroborated\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[hearsay]]'\n      - '[[scan]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "documented"


def test_no_resolved_evidence_floors_at_asserted(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(
            statements=(
                "statements:\n  - content: no evidence\n  - content: pending evidence\n    evidence:\n      - '[[future-invoice]]'\n"
            ),
        ),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "no evidence") == "asserted"
        assert _basis_of(store, "pending evidence") == "asserted"


def test_basis_upgrades_when_evidence_resolves_on_reindex(tmp_path: Path) -> None:
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[scan]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "asserted"  # evidence not yet present
        _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\n")
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "documented"


def test_source_kind_default_strength_is_corroborated(tmp_path: Path) -> None:
    _write(tmp_path / "Sources" / "paper.md", "id: paper\ntype: source\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        rows = store.query_nodes(where={"strength": "corroborated"}, limit=50, offset=0)
        assert {n.id for n in rows} == {"paper"}


def test_source_only_evidence_yields_corroborated_basis(tmp_path: Path) -> None:
    _write(tmp_path / "Sources" / "paper.md", "id: paper\ntype: source\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[paper]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "corroborated"


def test_adding_artifact_evidence_upgrades_basis_past_a_sources_corroborated_floor(tmp_path: Path) -> None:
    """A citation-only source caps basis at corroborated; once the same claim also cites an
    ingested artifact, best-evidence-wins upgrades basis to documented on the next reindex —
    the source link is never rewritten (source-and-decision-kinds)."""
    _write(tmp_path / "Sources" / "paper.md", "id: paper\ntype: source\n")
    _write(
        tmp_path / "Companies" / "1-acme" / "README.md",
        _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[paper]]'\n"),
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "corroborated"

        _write(tmp_path / "Artifacts" / "scan.md", "id: scan\ntype: artifact\n")
        _write(
            tmp_path / "Companies" / "1-acme" / "README.md",
            _company(statements="statements:\n  - content: employer\n    evidence:\n      - '[[paper]]'\n      - '[[scan]]'\n"),
        )
        index_vault(tmp_path, _reify_schemas(), store)
        assert _basis_of(store, "employer") == "documented"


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
        uris = [n.uri for n in graph.all_nodes()]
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
        uris = [n.uri for n in graph.all_nodes()]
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
