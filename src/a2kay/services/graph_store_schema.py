"""GraphStore's DDL and its one migration rule: another schema version is a rebuild.

Split out of ``graph_store.py`` (AK014 500-SLOC). ``GraphStore`` owns the read/write API
against the tables; this module owns what they look like.

There is no migration ladder (sqlite-graph-and-logs D4). The graph is derived, so a file
written under another ``SCHEMA_VERSION`` is emptied and the next index pass re-derives
every entity. That replaced nineteen guarded steps, two of them column renames DuckDB
would only take after dropping and rebuilding the table's indexes.
"""

from __future__ import annotations

import sqlite3
from typing import cast

from sqlite_sidecar import transaction

#: Bump on any change to the tables below: an open at another version empties the file.
#: 20 is the first SQLite schema (19 was DuckDB's last); 21 adds the sensitivity levels.
SCHEMA_VERSION = 21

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
CREATE INDEX IF NOT EXISTS edge_by_type ON edge(edge_type, target_uri);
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
    -- field, else of ``created``, as naive-UTC ``[when_lo, when_hi)`` in fixed-width ISO
    -- text (``sqlite_sidecar.to_text``), so text order is time order. ``when_source``
    -- names the field that won, so a real date can be told from the fallback.
    when_lo           TEXT,
    when_hi           TEXT,
    when_source       TEXT,
    -- What a create of this entity would fingerprint as (mcp-wire-v2 D15): a retried
    -- create within its window returns this node instead of making a twin.
    create_fp         TEXT,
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


def _statements(script: str) -> list[str]:
    """``script`` cut into whole statements (``executescript`` would COMMIT first)."""
    out: list[str] = []
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            out.append(pending.strip())
            pending = ""
    return out


def migrate(conn: sqlite3.Connection) -> None:
    """Create the schema on an empty file; empty a file written under another version.

    Called once per :meth:`GraphStore.open`, as one transaction. Emptying is safe because
    nothing in the graph is canonical: the next ``changed_only`` index pass finds no node
    and derives them all.
    """
    names = cast(
        "list[tuple[str]]", conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall()
    )
    tables = sorted(name for (name,) in names)
    row = None
    if "schema_meta" in tables:
        row = cast("tuple[int] | None", conn.execute("SELECT schema_version FROM schema_meta").fetchone())
    if row is not None and row[0] == SCHEMA_VERSION:
        conn.execute(_FILE_STAMP_DDL)
        return
    with transaction(conn):
        for table in tables:
            conn.execute(f'DROP TABLE "{table}"')
        for statement in _statements(_SCHEMA_SQL):
            conn.execute(statement)
        conn.execute(_FILE_STAMP_DDL)
        conn.execute("INSERT INTO schema_meta (schema_version) VALUES (?)", [SCHEMA_VERSION])


__all__ = ["NODE_FIELD_COLUMNS", "SCHEMA_VERSION", "migrate"]
