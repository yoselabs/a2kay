"""GraphStore's DDL and its one migration rule: another schema version is a rebuild.

Split out of ``graph_store.py`` (AK014 500-SLOC). ``GraphStore`` owns the read/write API
against the tables; this module owns what they look like.

There is no migration ladder (sqlite-graph-and-logs D4). The graph is derived, so a file
written under another ``SCHEMA_VERSION`` is emptied and the next index pass re-derives
every entity. That replaced nineteen guarded steps, two of them column renames DuckDB
would only take after dropping and rebuilding the table's indexes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlite_sidecar import ensure_schema

if TYPE_CHECKING:
    import sqlite3

#: Bump on any change to the tables below: an open at another version empties the file.
#: 20 is the first SQLite schema (19 was DuckDB's last); 21 adds the sensitivity levels; 22 the body digest;
#: 23 the projection queue per attachment (ADR 0054); 24 each attachment's sha256 as a property; 25 indexes the edge key (a2kay-1mdi).
#: 26 adds the computed unmatched-speaker property to existing conversations on rebuild; 27 drops machine labels from it.
SCHEMA_VERSION = 28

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
# And NOT "the fields a2kay manages". ``created``, ``updated`` and ``attachments``
# are system-managed too, and they are deliberately absent: they reach
# ``node_prop`` as ordinary properties, which is what makes
# ``graph.query(where={"created": …})`` match. Adding one here would silently break
# that query — no error, just nothing found.
NODE_FIELD_COLUMNS: frozenset[str] = frozenset({"type", "id", "title", "path"})

#: The property key under which each attachment's sha256 is indexed (schema 24): a create finds the entity that already
#: holds the same bytes (a2kay-wl94.17), and ``find`` filters on it and carries it as a column, so a job learns which files
#: are on file in one paged query instead of a read per entity (a2kay-z7pn). Computed, never authored.
ATTACHMENT_SHA = "attachment_sha256"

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
CREATE INDEX IF NOT EXISTS edge_by_type ON edge(edge_type, target_uri);
-- What a node that gains or loses a name looks up: the references naming it (a2kay-1mdi).
CREATE INDEX IF NOT EXISTS edge_by_key ON edge(key);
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
    -- 1 while an attachment of the entity waits for its projection (ADR 0054).
    projection_pending INTEGER NOT NULL DEFAULT 0,
    derived_from      TEXT,
    -- What the FILE declared, beside what a2kay resolved (a2kay-641.7). The path is
    -- authoritative for both id (ADR 0032) and type (okf-type-rename), so ``id`` and
    -- ``type`` above hold the resolved answer; these hold the frontmatter's own spelling
    -- so ``validate_vault`` can compare the two without re-opening every indexed file.
    -- NULL means the file declared none, which is not a mismatch.
    declared_id       TEXT,
    declared_type     TEXT,
    -- Domain time (02-time-and-order): the span of the kind's first non-empty ``time:``
    -- field, else of ``created``, as naive-UTC ``[when_lo, when_hi)`` in fixed-width ISO
    -- text (``sqlite_sidecar.to_text``), so text order is time order. ``when_source``
    -- names the field that won, so a real date can be told from the fallback.
    when_lo           TEXT,
    when_hi           TEXT,
    when_source       TEXT,
    -- What a create of this entity would fingerprint as (mcp-wire-v2 D15): a retried
    -- create within its window returns this node instead of making a twin.
    create_fp         TEXT,
    -- A digest of a non-trivial body (``content_checks.body_digest``), NULL for a short or
    -- heading-only one: a create whose body another entity of its kind holds is told so (ADR 0052).
    body_digest       TEXT,
    -- Sensitivity as a rank, 0 normal < 1 private < 2 restricted (entity-sensitivity D3).
    -- ``own`` is the entity's mark, else its kind's default, written at upsert;
    -- ``eff`` adds what containment passes down, derived after every index pass.
    sensitivity_own   INTEGER NOT NULL DEFAULT 0,
    sensitivity_eff   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS node_by_eff ON node(sensitivity_eff);
CREATE INDEX IF NOT EXISTS node_by_type ON node(type);
CREATE INDEX IF NOT EXISTS node_by_path ON node(path);
CREATE INDEX IF NOT EXISTS node_by_derived_from ON node(derived_from);

-- Resolution keys (kernel-identity): one row per non-structural string that
-- resolves to a node — each alias and the legal_name. NOT a per-field column:
-- the field's canonical home is the entity frontmatter; this is only the
-- equality index that link resolution consults. Rebuilt with its node on every
-- upsert. Generic (key, not field-named) by design — new identity strings never
-- require a schema change. ``fold`` is the key lowercased by Python, because SQLite's
-- ``lower`` folds ASCII only and the name tier ignores case in every script.
CREATE TABLE IF NOT EXISTS node_key (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    fold     TEXT NOT NULL,
    UNIQUE (node_uri, key)
);
CREATE INDEX IF NOT EXISTS node_key_by_key ON node_key(key);
CREATE INDEX IF NOT EXISTS node_key_by_fold ON node_key(fold);

-- Generic node properties (generic-node-properties): one row per scalar frontmatter
-- field (and one per element of a list field) that is NOT a structural column. Keyed
-- by (key, value) so ``query where`` filters any ontology field without a schema
-- change — the same generalization node_key gave resolution. Rebuilt with its node on
-- every upsert; both key and value bind as parameters on the query path.
--
-- Typed by the ontology's declaration, not by what YAML produced (02-time-and-order):
-- ``value`` is the canonical text every row has; ``num`` is set for an ``int`` field and
-- for an ordered enum (its rank); ``t_lo``/``t_hi`` for a ``datetime`` field and for the
-- store's own ``created``/``updated`` -- the naive-UTC span the value names, as fixed-width
-- ISO text, so ``2026-07`` is the whole month and equality is overlap.
CREATE TABLE IF NOT EXISTS node_prop (
    node_uri TEXT NOT NULL,
    key      TEXT NOT NULL,
    value    TEXT NOT NULL,
    num      REAL,
    t_lo     TEXT,
    t_hi     TEXT,
    UNIQUE (node_uri, key, value)
);
CREATE INDEX IF NOT EXISTS node_prop_by_kv ON node_prop(key, value);

{_EDGE_DDL}
"""

# Each indexed file's size and modified time, as they were just before it was last read
# (unblock-the-loop). A start parses only the files whose stamp moved: parsing every
# file's frontmatter was the whole cost of a start (82 s on a 7,388-note vault).
#
# Created on every open, outside the version rule: a graph from before this table keeps
# its nodes, and a file with no row only costs one parse. Bumping SCHEMA_VERSION here
# would have re-derived every entity on the first start after the upgrade.
_FILE_STAMP_DDL = """CREATE TABLE IF NOT EXISTS file_stamp (
    path     TEXT PRIMARY KEY,
    size     INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL
)"""

# The create dedupe asks for one fingerprint of one kind on every create; without this it reads every node of the kind.
# Made on every open, outside the version rule, like the table above: a graph written before it keeps its nodes.
_CREATE_FP_INDEX_DDL = "CREATE INDEX IF NOT EXISTS node_by_create_fp ON node(type, create_fp)"


def migrate(conn: sqlite3.Connection) -> None:
    """Create the schema on an empty file; empty a file written under another version.

    Called once per :meth:`GraphStore.open` (``sqlite_sidecar.ensure_schema``, one
    transaction). Emptying is safe because nothing in the graph is canonical: the next
    ``changed_only`` index pass finds no node and derives them all.
    """
    ensure_schema(conn, version=SCHEMA_VERSION, script=_SCHEMA_SQL)
    conn.execute(_FILE_STAMP_DDL)
    conn.execute(_CREATE_FP_INDEX_DDL)


__all__ = ["ATTACHMENT_SHA", "NODE_FIELD_COLUMNS", "SCHEMA_VERSION", "migrate"]
