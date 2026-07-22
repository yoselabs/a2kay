"""GraphStore's DDL + in-place migration ladder.

Split out of ``graph_store.py`` (AK014 500-SLOC): the schema SQL and the guarded
step-per-``SCHEMA_VERSION`` migration ladder are a self-contained, append-only
concern that ``GraphStore._migrate`` delegates to on every ``open()``.
``GraphStore`` owns the read/write API against the resulting tables; this module
owns only what the tables look like and how an older on-disk DB gets there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import duckdb

SCHEMA_VERSION = 11

_SCHEMA_SQL = """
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
    derived_from      TEXT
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
CREATE TABLE IF NOT EXISTS edge (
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
    # full re-scan. The node table has no secondary index on this column, so
    # (unlike the edge rename below) no index drop/recreate is needed.
    if "kind" in cols and "type" not in cols:
        conn.execute("ALTER TABLE node RENAME COLUMN kind TO type")
    if "entity_type" in cols and "type" not in cols:
        conn.execute("ALTER TABLE node RENAME COLUMN entity_type TO type")
    # v3 → v4 (okf-type-rename): the edge classifier column ``edge_kind`` →
    # ``edge_type``. Guarded in-place RENAME, mirroring the node rename above:
    # preserves any already-indexed edge rows without a full re-scan. DuckDB
    # refuses to rename a column while secondary indexes exist on the table, so
    # the two edge indexes are dropped first and re-created (IF NOT EXISTS,
    # identical to ``_SCHEMA_SQL``) after the rename.
    edge_cols = {r[1] for r in conn.execute("PRAGMA table_info('edge')").fetchall()}
    if "edge_kind" in edge_cols and "edge_type" not in edge_cols:
        conn.execute("DROP INDEX IF EXISTS edge_by_target")
        conn.execute("DROP INDEX IF EXISTS edge_by_pending")
        conn.execute("ALTER TABLE edge RENAME COLUMN edge_kind TO edge_type")
        conn.execute("CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri)")
        conn.execute("CREATE INDEX IF NOT EXISTS edge_by_pending ON edge(target_name_text)")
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
    row = conn.execute("SELECT schema_version FROM schema_meta").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_meta (schema_version) VALUES (?)", [SCHEMA_VERSION])
    elif int(row[0]) < SCHEMA_VERSION:
        conn.execute("UPDATE schema_meta SET schema_version = ?", [SCHEMA_VERSION])


__all__ = ["SCHEMA_VERSION", "migrate"]
