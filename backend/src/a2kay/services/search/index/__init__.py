from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import sqlite_sidecar
from anyembed import EmbeddingCache

from a2kay.services.search import embed
from a2kay.services.search.index.chunk_rows import INSERT as _INSERT
from a2kay.services.search.index.chunk_rows import Row as _Row
from a2kay.services.search.index.chunk_rows import rows_of_file
from a2kay.services.search.index.conn import as_blob, as_int, as_str, as_text, connect
from a2kay.services.search.index.reads import LEX_TERMS as LEX_TERMS
from a2kay.services.search.index.reads import GroupMatch as GroupMatch
from a2kay.services.search.index.vectors import (
    _WITH_PARENT,
    EMBED_CACHE_FILE,
    EMBED_ORDER,
    EMBED_RECENCY,
    SearchEmbeddings,
    embed_text,
    header,
)
from a2kay.services.search.index.vectors import (
    Coverage as Coverage,
)
from a2kay.services.search.match import FTS_CONFIG, FTS_TOKENIZE, fold_sql
from a2kay.vaultfiles.walk import VaultReader, iter_indexable

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI

SCHEMA_VERSION = 9

BUILT_MARKER = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:{SCHEMA_VERSION}:{FTS_CONFIG}"

_SCHEMA = (
    (
        "CREATE TABLE search_chunks(cid INTEGER PRIMARY KEY, node_uri TEXT, type TEXT, file TEXT NOT NULL, "
        "line INTEGER NOT NULL, emb BLOB, body TEXT NOT NULL, title TEXT, parent TEXT, heading TEXT, section TEXT, "
        "sens INTEGER NOT NULL DEFAULT 0, attachment TEXT, recency REAL NOT NULL DEFAULT 0)"
    ),
    "CREATE INDEX search_chunks_file ON search_chunks(file)",
    "CREATE INDEX search_chunks_key ON search_chunks(coalesce(node_uri, file))",
    "CREATE INDEX search_chunks_node ON search_chunks(node_uri)",
    f"CREATE INDEX search_chunks_pending ON search_chunks({EMBED_ORDER}, {EMBED_RECENCY}, cid) WHERE emb IS NULL",
    "CREATE INDEX search_chunks_embedded ON search_chunks(cid) WHERE emb IS NOT NULL",
    f"CREATE VIEW search_fts_src AS SELECT cid, {fold_sql('body')} AS body FROM search_chunks",  # noqa: S608
    f"CREATE VIRTUAL TABLE search_fts USING fts5(body, content='search_fts_src', content_rowid='cid', tokenize='{FTS_TOKENIZE}')",
)
_TRIGGERS = (
    (
        "CREATE TRIGGER search_chunks_ai AFTER INSERT ON search_chunks BEGIN "  # noqa: S608
        f"INSERT INTO search_fts(rowid, body) VALUES (new.cid, {fold_sql('new.body')}); END"
    ),
    (
        "CREATE TRIGGER search_chunks_ad AFTER DELETE ON search_chunks BEGIN "  # noqa: S608
        f"INSERT INTO search_fts(search_fts, rowid, body) VALUES ('delete', old.cid, {fold_sql('old.body')}); END"
    ),
)


@dataclass(frozen=True)
class BuildStats:
    files: int
    chunks: int


def _fts_integrity(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'search_fts'").fetchone() == (1,):
        conn.execute("INSERT INTO search_fts(search_fts) VALUES ('integrity-check')")


def integrity_ok(path: Path) -> bool:
    return sqlite_sidecar.integrity_ok(path, extra=_fts_integrity)


class SearchStore(SearchEmbeddings):
    @classmethod
    def open(cls, path: Path | str, *, cache: Path | None = None) -> SearchStore:
        if str(path) == ":memory:":
            return cls(connect(":memory:"))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        writer = connect(str(p))
        store = cls(connect(str(p)), writer, EmbeddingCache(cache or p.with_name(EMBED_CACHE_FILE)))
        store.path = p
        return store

    def is_built(self) -> bool:
        row = self._row("SELECT value FROM search_meta WHERE key = 'built'")
        return row is not None and row[0] == BUILT_MARKER

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        started = time.time()
        rows: list[_Row] = []
        file_count = 0
        paths = list(iter_indexable(vault))
        containers: dict[str, EntityURI | None] = {}
        for done, path in enumerate(paths, start=1):
            rel = str(path.relative_to(vault))
            file_rows = self._chunk_rows(vault, rel, schemas, VaultReader(vault, containers))
            if file_rows:
                file_count += 1
                rows.extend(file_rows)
            if self.progress is not None:
                self.progress(done, len(paths))

        with self._write() as con:
            con.execute("DROP TABLE IF EXISTS search_fts")
            con.execute("DROP VIEW IF EXISTS search_fts_src")
            con.execute("DROP TABLE IF EXISTS search_chunks")
            for ddl in _SCHEMA:
                con.execute(ddl)
            con.executemany(_INSERT, [r.values() for r in rows])
            con.execute("INSERT INTO search_fts(search_fts) VALUES ('rebuild')")
            for ddl in _TRIGGERS:
                con.execute(ddl)
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built', ?)", [BUILT_MARKER])
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built_at', ?)", [repr(started)])
        with self._wlock:
            self._writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return BuildStats(files=file_count, chunks=len(rows))

    def _chunk_rows(self, vault: Path, rel: str, schemas: dict[str, EntityType], reader: VaultReader) -> list[_Row]:
        return rows_of_file(vault, rel, schemas, reader, self.levels)

    def update_file(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> None:
        self.update_files(vault, [rel], schemas)

    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], reader: VaultReader | None = None) -> None:
        if not self.is_built():
            return
        reader = VaultReader(vault) if reader is None else reader
        rows = {rel: self._chunk_rows(vault, rel, schemas, reader) for rel in rels}
        with self._write() as con:
            for rel, file_rows in rows.items():
                kept = self._vectors_of(con, rel)
                con.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
                con.executemany(_INSERT, [r.values() for r in file_rows])
                if kept:
                    self._restore_vectors(con, rel, kept)

    @staticmethod
    def _file_texts(con: sqlite3.Connection, rel: str, *, only_embedded: bool) -> list[tuple[int, str, bytes | None]]:
        marked = " AND c.emb IS NOT NULL" if only_embedded else ""
        rows: list[tuple[object, ...]] = con.execute(
            f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading, c.emb {_WITH_PARENT} WHERE c.file = ?{marked}",
            [rel],
        ).fetchall()
        return [
            (as_int(r[0]), embed_text(as_str(r[1]), header(as_text(r[2]), as_text(r[3]), as_text(r[4]), as_text(r[5]))), as_blob(r[6]))
            for r in rows
        ]

    def _vectors_of(self, con: sqlite3.Connection, rel: str) -> dict[str, bytes]:
        return {text: emb for _cid, text, emb in self._file_texts(con, rel, only_embedded=True) if emb is not None}

    def _restore_vectors(self, con: sqlite3.Connection, rel: str, kept: dict[str, bytes]) -> None:
        con.executemany(
            "UPDATE search_chunks SET emb = ? WHERE cid = ?",
            [(kept[text], cid) for cid, text, _ in self._file_texts(con, rel, only_embedded=False) if text in kept],
        )

    def forget_files(self, is_gone: Callable[[str], bool]) -> None:
        if not self.is_built():
            return
        gone = sorted(rel for rel in {str(r[0]) for r in self._rows("SELECT DISTINCT file FROM search_chunks")} if is_gone(rel))
        if gone:
            with self._write() as con:
                con.executemany("DELETE FROM search_chunks WHERE file = ?", [(rel,) for rel in gone])

    def mark_rebuilt(self) -> None:
        with self._write() as con:
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built_at', ?)", [repr(time.time())])

    def restamp(self, levels: Mapping[str, int]) -> None:
        if not levels or not self.is_built():
            return
        with self._write() as con:
            con.executemany("UPDATE search_chunks SET sens = ? WHERE node_uri = ?", [(level, uri) for uri, level in levels.items()])

    def remove_file(self, rel: str) -> None:
        self.remove_files([rel])

    def remove_files(self, rels: Sequence[str]) -> None:
        if not rels or not self.is_built():
            return
        with self._write() as con:
            con.executemany("DELETE FROM search_chunks WHERE file = ?", [(rel,) for rel in rels])
