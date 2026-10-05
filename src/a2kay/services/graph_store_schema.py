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

SCHEMA_VERSION = 19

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

# One row per reference as written (edge-lifecycle). Identity is (source, edge_type,
# key): every part set, so the UNIQUE constraint is exact — no NULL in it counting as
# distinct from another NULL. `target_uri` is NULL while the reference waits for a
# target; binding and unbinding only ever set or clear it.
#
#   key     what the reference names, in the form resolution compares
#           (`core.uri.resolution_key`); for `contained_in` the parent's path, for an
#           owner → inline item edge the item's identity
#   text    the reference as written (`broken_refs` reports it); equals `key` for
#           structural rows
#   origin  how the edge was made, set once: `wikilink` (written [[x]]),
#           `frontmatter_ref` (a bare name in a declared field), `contained_in` (the
#           folder path), `derived` (owner → its inline item)
_EDGE_DDL = """CREATE TABLE IF NOT EXISTS edge (
    source_uri   TEXT NOT NULL,
    edge_type    TEXT NOT NULL,
    key          TEXT NOT NULL,
    text         TEXT NOT NULL,
    origin       TEXT NOT NULL,
    target_uri   TEXT,
    source_span  TEXT,
    UNIQUE (source_uri, edge_type, key)
);

CREATE INDEX IF NOT EXISTS edge_by_target ON edge(target_uri);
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
    declared_type     TEXT,
    -- Domain time (02-time-and-order): the span of the kind's first non-empty ``time:``
    -- field, else of ``created``, as naive-UTC ``[when_lo, when_hi)``. ``when_source``
    -- names the field that won, so a real date can be told from the fallback.
    when_lo           TIMESTAMP,
    when_hi           TIMESTAMP,
    when_source       TEXT,
    -- What a create of this entity would fingerprint as (mcp-wire-v2 D15): a retried
    -- create within its window returns this node instead of making a twin.
    create_fp         TEXT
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
--
-- Typed by the ontology's declaration, not by what YAML produced (02-time-and-order):
-- ``value`` is the canonical text every row has; ``num`` is set for an ``int`` field and
-- for an ordered enum (its rank); ``t_lo``/``t_hi`` for a ``datetime`` field and for the
-- store's own ``created``/``updated`` -- the naive-UTC span the value names, so
-- ``2026-07`` is the whole month and equality is overlap.
CREATE TABLE IF NOT EXISTS node_prop (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    value    TEXT NOT NULL,
    num      DOUBLE,
    t_lo     TIMESTAMP,
    t_hi     TIMESTAMP,
    UNIQUE (node_uri, key, value)
);

{_EDGE_DDL}
"""

# Created after the ladder, so a ``node_prop`` the v18 step rebuilt gets it too.
_NODE_PROP_INDEXES = "CREATE INDEX IF NOT EXISTS node_prop_by_kv ON node_prop(key, value);"

#: The node columns v18 adds, each with its SQL type; v19 adds ``create_fp``.
_V18_NODE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("when_lo", "TIMESTAMP"),
    ("when_hi", "TIMESTAMP"),
    ("when_source", "TEXT"),
    ("create_fp", "TEXT"),
)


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
    # Both go through the shelf's ``rename_column`` rather than a bare ALTER:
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
    # v3 → v4 renamed the edge's `edge_kind` → `edge_type` the same way; superseded by
    # v15 below, which rebuilds the edge table.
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
    # v9 → v10, v11 → v12: `authored` was added to edge and `wikilink` edge types were
    # renamed `mention`, both in place. Superseded by v15, which rebuilds the table.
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

    # v14 → v15 (edge-lifecycle): one row per reference as written, keyed by
    # (source, edge_type, key), with `origin` fixed at creation and `target_uri` the only
    # thing binding changes. The old table's identity had NULLs in its UNIQUE key and
    # dropped the text on binding, so its rows cannot be converted — and they need not
    # be: every edge is derived. The table is DROPPED and recreated rather than altered
    # (DuckDB refuses ALTER on a table with secondary indexes, and v12 showed its ART
    # index will not take a mass UPDATE), and clearing content_hash makes the next index
    # pass re-derive every entity, which refills it and rebuilds `node_key` with every
    # key a node answers to.
    edge_cols = {r[1] for r in conn.execute("PRAGMA table_info('edge')").fetchall()}
    if "key" not in edge_cols:
        conn.execute("DROP TABLE edge")
        conn.execute(_EDGE_DDL)
        conn.execute("UPDATE node SET content_hash = NULL")

    # v16 → v17 (a2kay-dhl.4): evidence matching is a kernel-pack job whose proposals
    # are asks in the vault, so the proposal table goes. Its pending rows are dropped:
    # the job re-asks them on its first sweep.
    conn.execute("DROP TABLE IF EXISTS evidence_proposal")

    # v17 → v18 (02-time-and-order): typed props and the node's domain time. ``node_prop``
    # is DROPPED and recreated rather than altered — DuckDB refuses ALTER on a table with a
    # secondary index, and every row is derived anyway. The node columns are guarded ADDs.
    # Both need a re-derive to fill, so content_hash is cleared, as v13 and v15 did: NULL
    # here would make "not yet re-indexed" and "no domain time" the same value.
    prop_cols = {r[1] for r in conn.execute("PRAGMA table_info('node_prop')").fetchall()}
    if "t_lo" not in prop_cols:
        conn.execute("DROP TABLE node_prop")
        conn.execute(_SCHEMA_SQL)
        conn.execute("UPDATE node SET content_hash = NULL")
    for column, sql_type in _V18_NODE_COLUMNS:
        if column not in cols:
            conn.execute(f"ALTER TABLE node ADD COLUMN {column} {sql_type}")
            conn.execute("UPDATE node SET content_hash = NULL")
    conn.execute(_NODE_PROP_INDEXES)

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
