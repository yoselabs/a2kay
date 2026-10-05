"""The one-time move of audit and run rows out of the DuckDB files (sqlite-graph-and-logs D7).

The audit log and run history are not derived: their DuckDB files hold rows nothing can
re-create. The first open of each SQLite store copies every row, checks the count, and
renames the old file to ``<name>.duckdb.migrated`` — never deletes it.

This is the only module that imports ``duckdb`` (an import-linter contract holds it to
that), and it imports it lazily, so a start with no old file never loads it. Remove the
module and the ``duckdb`` dependency once every instance has migrated (a later release).
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from a2kay.services.sqlite_sidecar import transaction

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Sequence
    from pathlib import Path

#: What a migrated file is renamed to: ``audit.duckdb`` → ``audit.duckdb.migrated``.
MIGRATED_SUFFIX = ".migrated"


class LegacyMigrationError(RuntimeError):
    """The old DuckDB rows could not be moved; neither file was changed."""


def adopt(
    conn: sqlite3.Connection,
    legacy: Path,
    *,
    table: str,
    columns: Sequence[str],
    decode: Callable[[dict[str, Any]], Sequence[object]],
    target: Path | str,
) -> int:
    """Copy every row of ``table`` from the DuckDB file ``legacy`` into ``conn``; retire it.

    ``columns`` are read from the DuckDB table (a column it lacks reads as NULL, so an
    older schema migrates too) and ``decode`` turns one row, keyed by column, into the
    values of the SQLite ``INSERT`` in ``columns`` order. Returns how many rows it copied.

    If the SQLite table already holds rows, equal counts mean a copy that finished before
    the rename (the rename is completed now); anything else raises
    :class:`LegacyMigrationError` and changes nothing. No old file, no work.
    """
    if not legacy.exists():
        return 0
    rows = _read(legacy, table, columns)
    marks = ", ".join("?" for _ in columns)
    with transaction(conn):
        existing = _count(conn, table)
        if existing and existing != len(rows):
            msg = (
                f"{legacy} holds {len(rows)} {table} rows and {target} already holds {existing}: "
                "they diverged, so neither is changed. Move one aside and restart."
            )
            raise LegacyMigrationError(msg)
        copied = 0
        if not existing:
            conn.executemany(
                f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",  # noqa: S608 — the store's own fixed names
                [decode(row) for row in rows],
            )
            copied = _count(conn, table)
            if copied != len(rows):
                msg = f"{target} took {copied} of the {len(rows)} {table} rows in {legacy}; nothing was kept"
                raise LegacyMigrationError(msg)
    _retire(legacy)
    return copied


def _read(legacy: Path, table: str, columns: Sequence[str]) -> list[dict[str, Any]]:
    import duckdb  # noqa: PLC0415 — only a start that finds an old file pays for it

    try:
        src = duckdb.connect(str(legacy), read_only=True)
    except duckdb.Error as exc:
        msg = f"{legacy} could not be read as the previous DuckDB store ({exc}); it was left as it is"
        raise LegacyMigrationError(msg) from exc
    try:
        present = {str(r[1]) for r in src.execute(f"PRAGMA table_info('{table}')").fetchall()}
        if not present:
            return []
        select = ", ".join(c if c in present else f"NULL AS {c}" for c in columns)
        fetched = src.execute(f"SELECT {select} FROM {table}").fetchall()  # noqa: S608 — fixed names
    except duckdb.Error as exc:
        msg = f"{legacy} could not be read as the previous DuckDB store ({exc}); it was left as it is"
        raise LegacyMigrationError(msg) from exc
    finally:
        src.close()
    return [dict(zip(columns, row, strict=True)) for row in fetched]


def _count(conn: sqlite3.Connection, table: str) -> int:
    row = cast("tuple[int] | None", conn.execute(f"SELECT count(*) FROM {table}").fetchone())  # noqa: S608 — a fixed name
    return row[0] if row else 0


def _retire(legacy: Path) -> None:
    """Rename the file and its ``.wal`` to ``*.migrated``; an earlier one is never overwritten."""
    for src in (legacy, legacy.with_name(legacy.name + ".wal")):
        if not src.exists():
            continue
        dst = src.with_name(src.name + MIGRATED_SUFFIX)
        if dst.exists():
            dst = src.with_name(f"{src.name}{MIGRATED_SUFFIX}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}")
        with contextlib.suppress(FileNotFoundError):  # another process retired it first
            src.rename(dst)


def as_utc(value: object, *, naive_is_local: bool) -> datetime | None:
    """A DuckDB timestamp as an aware UTC ``datetime``.

    DuckDB's ``TIMESTAMP`` stored an aware value converted to naive *local* time (the audit
    log's ``ts``), so ``naive_is_local`` reads a naive value as local; ``TIMESTAMPTZ``
    comes back aware.
    """
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.astimezone(UTC) if naive_is_local else value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


__all__ = ["MIGRATED_SUFFIX", "LegacyMigrationError", "adopt", "as_utc"]
