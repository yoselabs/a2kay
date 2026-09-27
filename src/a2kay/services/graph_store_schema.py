"""GraphStore's DDL + in-place migration ladder.

Split out of ``graph_store.py`` (AK014 500-SLOC): the schema SQL and the guarded
step-per-``SCHEMA_VERSION`` migration ladder are a self-contained, append-only
concern that ``GraphStore._migrate`` delegates to on every ``open()``.
``GraphStore`` owns the read/write API against the resulting tables; this module
owns only what the tables look like and how an older on-disk DB gets there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from duckdb_sidecar import rename_column

if TYPE_CHECKING:
    import duckdb

SCHEMA_VERSION = 14

# The edge table + its indexes, named so the v12 rebuild recreates exactly what
# `_SCHEMA_SQL` declares rather than a hand-copied twin that can drift.
# The ``node`` columns that MIRROR a frontmatter key — declared once, because three
# things need the same answer and used to spell it out separately: this DDL, what
# ``graph.query(where=…)`` may filter on structurally
# (``graph_store._QUERY_WHERE_FIELDS``), and what the indexer must NOT re-project as a
# generic property (``graph_indexer._PROP_SKIP_FIELDS``) — a key already held as a
# column would otherwise be queryable by two different paths with two different
# spellings of the same value.
#
# NOT every column: ``uri``, ``content_hash`` and ``derived_from`` are derived by the
# indexer and correspond to no frontmatter key, so they are neither filterable as an
# authored field nor at risk of being double-projected.
#
# And NOT "the fields a2kay manages". ``created``, ``updated``, ``attachments`` and
# ``projection`` are system-managed too, and they are deliberately absent: they reach
# ``node_prop`` as ordinary properties, which is what makes
# ``graph.query(where={"created": …})`` match. Adding one here would silently break
# that query — no error, just nothing found.
NODE_FIELD_COLUMNS: frozenset[str] = frozenset({"type", "id", "title", "path", "projection_status"})

# And NOT ``declared_id`` / ``declared_type``. Those hold what the FILE said, beside the
# columns holding what a2kay resolved — the pair `validate_vault` compares. They are
# spelled differently from their frontmatter keys precisely so they are not the column
# `where={"id": …}` filters on (that still means the resolved id, which is identity) and
# not a key `_PROP_SKIP_FIELDS` drops.

_EDGE_DDL = """CREATE TABLE IF NOT EXISTS edge (
    source_uri        TEXT NOT NULL,
    target_uri        TEXT,
    edge_type         TEXT NOT NULL,
    origin            TEXT NOT NULL,
    source_span       TEXT,
    confidence        REAL DEFAULT 1.0,
    target_name_text  TEXT,
    authored          TEXT,
    UNIQUE (source_uri, edge_type, target_uri, target_name_text)
);

CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri);
CREATE INDEX IF NOT EXISTS edge_by_pending ON edge(target_name_text);
"""

_SCHEMA_SQL = f"""
CREATE TABLE IF NOT EXISTS schema_meta (
    schema_version INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS node (
    uri               TEXT PRIMARY KEY,
    type              TEXT NOT NULL,
    id                TEXT NOT NULL,
    title             TEXT,
    path              TEXT,
    content_hash      TEXT,
    projection_status TEXT,
    derived_from      TEXT,
    -- What the FILE declared, beside what a2kay resolved (a2kay-641.7). The path is
    -- authoritative for both id (ADR 0032) and type (okf-type-rename), so ``id`` and
    -- ``type`` above hold the resolved answer; these hold the frontmatter's own spelling
    -- so ``validate_vault`` can compare the two without re-opening every indexed file.
    -- NULL means the file declared none, which is not a mismatch.
    declared_id       TEXT,
    declared_type     TEXT
);

-- Resolution keys (kernel-identity): one row per non-structural string that
-- resolves to a node — each alias and the legal_name. NOT a per-field column:
-- the field's canonical home is the entity frontmatter; this is only the
-- equality index that link resolution consults. Rebuilt with its node on every
-- upsert. Generic (key, not field-named) by design — new identity strings never
-- require a schema change.
CREATE TABLE IF NOT EXISTS node_key (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    UNIQUE (node_uri, key)
);
CREATE INDEX IF NOT EXISTS node_key_by_key ON node_key(key);

-- Generic node properties (generic-node-properties): one row per scalar frontmatter
-- field (and one per element of a list field) that is NOT a structural column. Keyed
-- by (key, value) so ``query where`` filters any ontology field without a schema
-- change — the same generalization node_key gave resolution. Rebuilt with its node on
-- every upsert; both key and value bind as parameters on the query path.
CREATE TABLE IF NOT EXISTS node_prop (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    value    TEXT NOT NULL,
    UNIQUE (node_uri, key, value)
);
CREATE INDEX IF NOT EXISTS node_prop_by_kv ON node_prop(key, value);

-- edge keyed by (source, type, target-or-pending-name) so pending and
-- resolved variants of the same logical edge can coexist briefly during
-- promotion. Duplicates of (source, type, target) are deduped.
{_EDGE_DDL}

-- Proposed evidence links awaiting a human (evidence-verification D1). A proposal is
-- a guess, not knowledge: it lives here rather than in the vault so it never pollutes
-- the graph it reasons about. Unlike every other table here it is NOT derived and NOT
-- swept on reindex -- a dismissal must outlive a re-scan, or the same rejected match
-- returns forever. Orphans (a statement whose content was edited, changing its
-- content-derived uri) are dropped on read by joining to node, which is also what
-- garbage-collects them.
--
-- `status` is 'pending' | 'dismissed'. There is deliberately no 'accepted': accepting
-- is a vault write, after which the statement carries evidence, stops being open, and
-- stops matching on its own.
CREATE TABLE IF NOT EXISTS evidence_proposal (
    statement_uri TEXT NOT NULL,
    evidence_uri  TEXT NOT NULL,
    score         REAL NOT NULL DEFAULT 0.0,
    reason        TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'pending',
    created_at    TEXT NOT NULL DEFAULT '',
    UNIQUE (statement_uri, evidence_uri)
);

CREATE INDEX IF NOT EXISTS evidence_proposal_by_status ON evidence_proposal(status);
CREATE INDEX IF NOT EXISTS evidence_proposal_by_evidence ON evidence_proposal(evidence_uri);
"""


def migrate(conn: duckdb.DuckDBPyConnection) -> None:
    """Apply the schema DDL, then walk the guarded in-place migration ladder up to
    :data:`SCHEMA_VERSION`. Every step is idempotent (a column-presence or
    table-existence guard), so calling this on an already-current DB is a no-op
    beyond the version read. Called once per :meth:`GraphStore.open`.
    """
    conn.execute(_SCHEMA_SQL)
    # v1 → v2: add content_hash to pre-existing node tables.
    cols = {r[1] for r in conn.execute("PRAGMA table_info('node')").fetchall()}
    if "content_hash" not in cols:
        conn.execute("ALTER TABLE node ADD COLUMN content_hash TEXT")
    # v5 → v6 (attachment-projection D-2): add the nullable projection_status
    # column in place. Guarded ADD COLUMN, mirroring the content_hash guard —
    # existing rows get NULL (not projecting) and the graph is rebuildable, so
    # no full re-scan is needed. The column is the durable projection queue.
    if "projection_status" not in cols:
        conn.execute("ALTER TABLE node ADD COLUMN projection_status TEXT")
    # v6 → v7 (kernel-identity): the node_key resolution index is created by
    # _SCHEMA_SQL (IF NOT EXISTS). It is rebuildable from files, so existing
    # vaults populate it on the next reindex — no in-place data migration.
    # v2 → v5: the node classifier column has had three spellings across
    # history — ``kind`` (pre-okf), the okf-type-rename spelling, and now
    # ``type`` (type-identifier-convention). Both historical guards land the
    # column directly on ``type`` so any already-indexed rows survive without a
    # full re-scan.
    #
    # v3 → v4 (okf-type-rename): the edge classifier column ``edge_kind`` →
    # ``edge_type``, the same shape one table over.
    #
    # All three go through the shelf's ``rename_column`` rather than a bare ALTER:
    # DuckDB refuses to rename a column while any secondary index exists on the
    # table, so the table's indexes have to be dropped and rebuilt around the
    # rename. That used to be spelled out here for ``edge`` (which has two) and
    # skipped for ``node`` (which then had none) — a distinction that stopped being
    # true the moment ``node_by_derived_from`` was added below, and which the guard
    # above it has been silently carrying since. ``rename_column`` reads the real
    # index set, so neither table depends on a comment staying accurate; it returns
    # False when there is nothing to rename, which is every already-migrated vault.
    rename_column(conn, table="node", old="kind", new="type")
    rename_column(conn, table="node", old="entity_type", new="type")
    rename_column(conn, table="edge", old="edge_kind", new="edge_type")
    edge_cols = {r[1] for r in conn.execute("PRAGMA table_info('edge')").fetchall()}
    # v7 → v8 (reify-statements D3): add the nullable derived_from column — the
    # owner URI a derived (fileless statement) node was projected from; NULL for
    # file-backed nodes. Guarded ADD COLUMN mirrors the content_hash/projection_status
    # precedent; rebuildable, so no re-scan. Done AFTER the node column RENAMEs above:
    # DuckDB refuses to rename a column while any index exists on the table, so the
    # derived_from index must be created only once those renames are complete.
    if "derived_from" not in cols:
        conn.execute("ALTER TABLE node ADD COLUMN derived_from TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS node_by_derived_from ON node(derived_from)")
    # NB: deliberately NO secondary index on node(id)/node(title). Investigated
    # 2026-07-11 as a fix for reindex CPU: DuckDB's optimizer seq-scans a
    # few-thousand-row table regardless (it won't use them at this scale), AND an
    # ART index on node(title) — which for reified statement nodes holds the full
    # statement text — trips the "Failed to delete all rows from index" fatal under
    # the upsert DELETE+INSERT churn. The real fix for the O(n^2) reindex was making
    # per-write / boot / reconcile all use index_vault(changed_only=True); indexing
    # was both useless and unsafe here.
    # v8 → v9 (generic-node-properties): the node_prop table is created by _SCHEMA_SQL
    # (IF NOT EXISTS). It is rebuildable from files, so an existing index gains the
    # empty table and repopulates on the next reindex — no in-place data migration,
    # mirroring node_key's introduction. Only the version bump records it.
    # v9 → v10 (generic-edge-extraction D-C): add the nullable edge.authored column
    # (``'wikilink' | 'ref'``), recording whether a pending edge's source text was an
    # explicit `[[wikilink]]` or a bare declared-relation value — the axis
    # ``broken_refs`` filters on. Guarded ADD COLUMN mirrors the content_hash/
    # projection_status/derived_from precedents. Existing rows default to
    # ``'wikilink'`` on upgrade so today's genuine broken refs are preserved until
    # the next full reindex re-derives authorship precisely.
    if "authored" not in edge_cols:
        conn.execute("ALTER TABLE edge ADD COLUMN authored TEXT")
        conn.execute("UPDATE edge SET authored = 'wikilink' WHERE authored IS NULL")
    # v10 → v11 (evidence-verification D1): the evidence_proposal table is created by
    # _SCHEMA_SQL (IF NOT EXISTS). Purely additive with no backfill — an existing index
    # gains the empty table and accrues proposals as evidence arrives. Note this is the
    # first table here that is NOT rebuildable from files: a dismissal is a human
    # decision with no on-disk source, so it must never be dropped by a reindex.
    # v11 → v12 (body-links-are-mentions): a body `[[link]]` is a MENTION, not a
    # relation, and `wikilink` was doing double duty — it is also the `origin`/
    # `authored` value meaning "spelled as a link", which is true of frontmatter
    # refs too. `edge_type` now names the kind of claim only. Rewritten in place
    # rather than left to a reindex: the rows are correct, only their label was
    # ambiguous, and a caller filtering `edge_type` must not see a mixed table in
    # between.
    #
    # Rebuilt, NOT updated. `edge_type` is a column of edge's UNIQUE constraint,
    # which DuckDB backs with an ART index, and an UPDATE therefore deletes and
    # reinserts every touched index entry. Measured against the real 2441-node
    # vault, that raises `FATAL Error: Failed to delete all rows from index. Only
    # deleted 257 out of 599 rows` — the index had already accumulated damage from
    # ordinary reindex churn (the hazard duckdb-sidecar's README documents), and a
    # FATAL poisons the connection rather than raising something recoverable. A
    # CTAS + swap never touches the index at all. It also cannot hit a uniqueness
    # collision: nothing emitted `mention` before this version.
    legacy = conn.execute("SELECT count(*) FROM edge WHERE edge_type = 'wikilink'").fetchone()
    if legacy is not None and legacy[0]:
        conn.execute("""
            CREATE OR REPLACE TABLE edge_v12 AS
            SELECT source_uri, target_uri,
                   CASE WHEN edge_type = 'wikilink' THEN 'mention' ELSE edge_type END AS edge_type,
                   origin, source_span, confidence, target_name_text, authored
            FROM edge
        """)
        conn.execute("DROP TABLE edge")
        conn.execute(_EDGE_DDL)
        conn.execute("INSERT INTO edge SELECT * FROM edge_v12")
        conn.execute("DROP TABLE edge_v12")

    # v12 → v13 (a2kay-641.7): the frontmatter's own ``id:`` and ``type:`` spellings,
    # stored beside the resolved ones. `validate_vault` used to recover them by re-reading
    # every indexed node file — a second parse of what extraction already had and threw
    # away, O(vault) disk reads per call.
    #
    # Unlike every guarded ADD COLUMN above, this one BACKFILLS, by clearing content_hash
    # so the next index pass treats every node as changed. The others could leave NULL
    # because NULL was a real value there (not projecting, not derived). Here NULL means
    # "the file declared no id", so leaving it would make "not yet re-indexed" and "no
    # declared id" the same value — and `validate_vault` would quietly report zero
    # mismatches on an upgraded vault instead of failing. One boot pays a full re-derive.
    if "declared_id" not in cols:
        conn.execute("ALTER TABLE node ADD COLUMN declared_id TEXT")
        conn.execute("ALTER TABLE node ADD COLUMN declared_type TEXT")
        conn.execute("UPDATE node SET content_hash = NULL")

    row = conn.execute("SELECT schema_version FROM schema_meta").fetchone()
    # v13 → v14 (ADR 0038): edges are named after the field that declares them
    # (`has_statement` → `statements`, `about` → `link`, `supported_by` → `evidence`) and
    # the graph no longer stores a `basis`. Nothing here can rename those rows correctly
    # — the new names come from each vault's ontology — so clear content_hash and let
    # the next index pass re-derive every entity, as v13 did. Re-deriving an owner
    # sweeps its old item nodes, with their `basis`, and all its old edges.
    if row is not None and int(row[0]) < 14:
        conn.execute("UPDATE node SET content_hash = NULL")
    if row is None:
        conn.execute("INSERT INTO schema_meta (schema_version) VALUES (?)", [SCHEMA_VERSION])
    elif int(row[0]) < SCHEMA_VERSION:
        conn.execute("UPDATE schema_meta SET schema_version = ?", [SCHEMA_VERSION])


__all__ = ["SCHEMA_VERSION", "migrate"]
