from __future__ import annotations

from typing import TYPE_CHECKING

from sqlite_sidecar import ensure_schema

if TYPE_CHECKING:
    import sqlite3

SCHEMA_VERSION = 28

NODE_FIELD_COLUMNS: frozenset[str] = frozenset({"type", "id", "title", "path"})

ATTACHMENT_SHA = "attachment_sha256"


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

_FILE_STAMP_DDL = """CREATE TABLE IF NOT EXISTS file_stamp (
    path     TEXT PRIMARY KEY,
    size     INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL
)"""

_CREATE_FP_INDEX_DDL = "CREATE INDEX IF NOT EXISTS node_by_create_fp ON node(type, create_fp)"


def migrate(conn: sqlite3.Connection) -> None:
    ensure_schema(conn, version=SCHEMA_VERSION, script=_SCHEMA_SQL)
    conn.execute(_FILE_STAMP_DDL)
    conn.execute(_CREATE_FP_INDEX_DDL)


__all__ = ["ATTACHMENT_SHA", "NODE_FIELD_COLUMNS", "SCHEMA_VERSION", "migrate"]
