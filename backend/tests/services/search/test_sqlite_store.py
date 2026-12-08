"""The SQLite search store's own contract: readers during writes, the built marker, the
capped any-word query, and what counts as damage (sqlite-search). No embedding model."""

from __future__ import annotations

import re
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
from typing import TYPE_CHECKING

import pytest
from sqlite_sidecar import is_corruption, unreadable

from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.services.derived_store import needs_rebuild, set_aside
from a2kay.services.indexes import SearchIndex
from a2kay.services.search import embed
from a2kay.services.search.index import SearchStore, integrity_ok
from a2kay.services.search.index.chunk_rows import Row
from a2kay.services.search.index.conn import Reader
from a2kay.services.search.index.reads import LEX_TERMS
from a2kay.services.search.query import _word_pattern, search

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType


class _Schemas:
    schemas: dict[str, EntityType] = {}  # noqa: RUF012 — a read-only stand-in for OntologyStore


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    v.mkdir()
    (v / "note.md").write_text("# Misc\nTicket R189 filed 2026-09-14. The ledger rounds totals.\n", encoding="utf-8")
    for i in range(6):
        (v / f"common-{i}.md").write_text(f"# Common {i}\nThe ledger rounds totals for Fabrikam every quarter.\n", encoding="utf-8")
    (v / "rare.md").write_text("# Rare\nOnly here: zephyrine.\n", encoding="utf-8")
    return v


def _built(tmp_path: Path) -> tuple[SearchStore, Path]:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "derived" / "search.sqlite")
    store.build(v, {})
    return store, v


def _files(store: SearchStore, hits: list[tuple[int, float]]) -> set[str]:
    return {row["file"] for cid, _ in hits if (row := store.chunk(cid)) is not None}


# --- readers during writes ----------------------------------------------------


def test_the_store_opens_under_a_missing_directory(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "a" / "b" / "search.sqlite")
    assert (tmp_path / "a" / "b").is_dir()
    store.close()


def test_another_connection_reads_the_last_commit_during_a_write(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    with store._write() as con:
        con.execute("DELETE FROM search_chunks WHERE file = 'note.md'")
        other = SearchStore.open(tmp_path / "derived" / "search.sqlite")
        assert _files(other, other.lex("R189", 10, visibility=FULL)) == {"note.md"}
        other.close()
    assert store.lex("R189", 10, visibility=FULL) == []
    store.close()


def test_another_process_reads_the_last_commit_during_a_write(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    path = tmp_path / "derived" / "search.sqlite"
    reader = textwrap.dedent(
        """
        import sqlite3, sys
        con = sqlite3.connect(sys.argv[1], timeout=0)
        rows = con.execute(
            "SELECT c.file FROM search_fts JOIN search_chunks c ON c.cid = search_fts.rowid "
            "WHERE search_fts MATCH ?", ['"r189"']
        ).fetchall()
        print(sorted({r[0] for r in rows}))
        """
    )
    with store._write() as con:
        con.execute("DELETE FROM search_chunks WHERE file = 'note.md'")
        out = subprocess.run([sys.executable, "-c", reader, str(path)], capture_output=True, text=True, timeout=30, check=True)
    assert out.stdout.strip() == "['note.md']"
    store.close()


def test_a_failed_update_keeps_the_files_previous_chunks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, v = _built(tmp_path)
    (v / "note.md").write_text("# Misc\nnew text wibblewob.\n", encoding="utf-8")

    def broken(*_: object) -> list[Row]:
        return [Row(None, None, "note.md", 1, None)]  # type: ignore[arg-type]  # body NOT NULL: the insert fails after the delete

    monkeypatch.setattr(store, "_chunk_rows", broken)
    with pytest.raises(sqlite3.IntegrityError):
        store.update_file(v, "note.md", {})
    assert _files(store, store.lex("R189", 10, visibility=FULL)) == {"note.md"}
    assert integrity_ok(tmp_path / "derived" / "search.sqlite")
    store.close()


# --- the built marker -----------------------------------------------------------


def test_an_index_built_under_another_tokenizer_is_cold_and_ensure_rebuilds_it(tmp_path: Path) -> None:
    store, v = _built(tmp_path)
    store._writer.execute("UPDATE search_meta SET value = value || '-old-tokenizer' WHERE key = 'built'")
    assert store.is_built() is False
    SearchIndex(v, _Schemas(), store).ensure()
    assert store.is_built() is True
    assert _files(store, store.lex("R189", 10, visibility=FULL)) == {"note.md"}
    store.close()


def test_the_only_virtual_table_is_the_keyword_index_and_vectors_are_dim_float32(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    virtual = store._conn.execute("SELECT name FROM sqlite_master WHERE sql LIKE 'CREATE VIRTUAL TABLE%'").fetchall()
    assert virtual == [("search_fts",)]
    row = store.pending(1)[0]
    store.fill([(row.cid, row.text, [0.5] * embed.EMBED_DIM)])
    assert store._conn.execute("SELECT length(emb) FROM search_chunks WHERE cid = ?", [row.cid]).fetchone() == (4 * embed.EMBED_DIM,)
    store.close()


def test_an_index_built_before_the_yo_fold_is_cold(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    before = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:2:porter unicode61 remove_diacritics 2"
    store._writer.execute("UPDATE search_meta SET value = ? WHERE key = 'built'", [before])
    assert store.is_built() is False
    store.close()


# --- other scripts -----------------------------------------------------------------


def _ru_vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    v.mkdir()
    (v / "yard.md").write_text("# Двор\nВо дворе стоит ёлка, рядом мой ёж.\n", encoding="utf-8")
    filler = "слово " * 60
    (v / "city.md").write_text(f"# Город\nМосквач у склада. {filler}Склад в Москва-сити, поставка 2026-09.\n", encoding="utf-8")
    (v / "car.md").write_text("# Машина\nСтарый Москвач у ворот.\n", encoding="utf-8")
    (v / "plain.md").write_text("# Сад\nВ саду растет елка без ежа.\n", encoding="utf-8")
    return v


def _ru_built(tmp_path: Path) -> tuple[SearchStore, Path]:
    v = _ru_vault(tmp_path)
    store = SearchStore.open(tmp_path / "derived" / "search.sqlite")
    store.build(v, {})
    return store, v


def _matched(store: SearchStore, words: list[str], exact: list[str]) -> set[str]:
    return {m.key for m in store.matches(words, exact, visibility=FULL)}


@pytest.mark.parametrize(
    ("words", "exact", "expected"),
    [
        *(
            pytest.param([spelling], [], {"yard.md", "plain.md"}, id=f"yo-and-ye-are-one-letter-for-a-word-{spelling}")
            for spelling in ("ёлка", "елка", "ЁЛКА")
        ),
        *(
            pytest.param([], [f"стоит {spelling}"], {"yard.md"}, id=f"yo-and-ye-are-one-letter-for-an-exact-phrase-{spelling}")
            for spelling in ("ёлка", "елка")
        ),
        pytest.param(["мой"], [], {"yard.md"}, id="a-word-with-short-i-finds-itself"),
    ],
)
def test_a_cyrillic_spelling_matches(tmp_path: Path, words: list[str], exact: list[str], expected: set[str]) -> None:
    store, _ = _ru_built(tmp_path)
    assert _matched(store, words, exact) == expected
    store.close()


def test_a_cyrillic_exact_term_matches_whole_and_never_a_longer_word(tmp_path: Path) -> None:
    store, _ = _ru_built(tmp_path)
    assert _matched(store, [], ["Москва-сити"]) == {"city.md"}
    hits = search(store, '"Москва"', visibility=FULL).hits
    assert [h.file for h in hits] == ["city.md"]
    assert "Москва-сити" in hits[0].snippet
    assert "Москвач" not in hits[0].snippet  # the snippet opens at the whole word, not inside a longer one
    store.close()


def test_a_word_locates_its_snippet_at_a_word_start_in_any_script() -> None:
    assert re.search(_word_pattern("воротами"), "заворот и ворота") is not None
    assert re.search(_word_pattern("воротами"), "заворот") is None


def test_a_yo_file_updates_and_removes_cleanly(tmp_path: Path) -> None:
    store, v = _ru_built(tmp_path)
    path = tmp_path / "derived" / "search.sqlite"
    (v / "yard.md").write_text("# Двор\nТеперь там только её ёж и ещё один.\n", encoding="utf-8")
    store.update_file(v, "yard.md", {})
    assert integrity_ok(path)
    assert _matched(store, ["ёлка"], []) == {"plain.md"}
    assert _matched(store, ["еще"], []) == {"yard.md"}
    store.remove_file("yard.md")
    assert integrity_ok(path)
    assert _matched(store, ["ёж"], []) == set()
    store.close()


# --- the capped any-word query ----------------------------------------------------


def _long_text() -> str:
    # 90 distinct words absent from the index, the common words, and one rare word.
    filler = " ".join(f"filler{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(90))
    return f"{filler} ledger rounds totals fabrikam quarter zephyrine"


def test_a_long_text_queries_with_its_rarest_terms(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    terms = store.lex_terms(_long_text())
    assert len(terms) <= LEX_TERMS
    assert "zephyrine" in terms
    assert not any(t.startswith("filler") for t in terms)  # the index holds none of them
    assert "rounds" in terms  # kept as written; its stem `round` is what the index counts
    assert _files(store, store.lex(_long_text(), 3, visibility=FULL)) >= {"rare.md"}
    store.close()


def test_the_rarest_terms_win_when_more_than_the_cap_are_indexed(tmp_path: Path) -> None:
    v = tmp_path / "vault"
    v.mkdir()
    words = [f"word{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(40)]
    # word i occurs in i + 1 files: the first ones are the rarest.
    for f in range(40):
        (v / f"f{f}.md").write_text("# F\n" + " ".join(w for i, w in enumerate(words) if f <= i) + "\n", encoding="utf-8")
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, {})
    assert store.lex_terms(" ".join(words)) == words[:LEX_TERMS]  # in the text's order
    assert set(store.lex_terms(" ".join(reversed(words)))) == set(words[:LEX_TERMS])
    store.close()


def test_the_cap_still_counts_after_a_rebuild(tmp_path: Path) -> None:
    """The vocab table is the reader's; a rebuild drops and recreates the FTS5 table under it."""
    store, v = _built(tmp_path)
    before = store.lex_terms(_long_text())
    store.build(v, {})
    assert store.lex_terms(_long_text()) == before
    memory = SearchStore.open(":memory:")
    memory.build(v, {})
    memory.build(v, {})
    assert memory.lex_terms(_long_text()) == before
    memory.close()
    store.close()


def test_a_short_text_is_queried_whole(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    assert store.lex_terms("ledger notindexed zephyrine") == ["ledger", "notindexed", "zephyrine"]
    store.close()


# --- damage -----------------------------------------------------------------------


def _not_a_database(tmp_path: Path) -> Path:
    path = tmp_path / "derived" / "search.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"this is not a database, it is a fictional ledger " * 200)
    return path


def _error_of(fn: object) -> sqlite3.Error:
    try:
        fn()  # type: ignore[operator]
    except sqlite3.Error as exc:
        return exc
    msg = "no error raised"
    raise AssertionError(msg)


def test_a_file_that_is_not_a_database_is_corruption(tmp_path: Path) -> None:
    path = _not_a_database(tmp_path)
    exc = _error_of(lambda: sqlite3.connect(path).execute("SELECT * FROM sqlite_master").fetchall())
    assert is_corruption(exc)
    assert integrity_ok(path) is False


def test_a_locked_database_is_not_corruption(tmp_path: Path) -> None:
    store, _ = _built(tmp_path)
    other = sqlite3.connect(tmp_path / "derived" / "search.sqlite", timeout=0, isolation_level=None)
    with store._write():
        exc = _error_of(lambda: other.execute("BEGIN IMMEDIATE"))
    other.close()
    assert isinstance(exc, sqlite3.OperationalError)
    assert not is_corruption(exc)
    assert integrity_ok(tmp_path / "derived" / "search.sqlite") is True
    store.close()


class _Raising:
    def __init__(self, path: Path, exc: Exception) -> None:
        self.path = path
        self._exc = exc

    def is_built(self) -> bool:
        return True

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> object:
        raise self._exc

    def embed_pending(self) -> int:
        return 0

    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], reader: object = None) -> None:
        raise self._exc

    def forget_files(self, is_gone: Callable[[str], bool]) -> None:
        raise self._exc

    def mark_rebuilt(self) -> None:
        raise self._exc

    def remove_files(self, rels: Sequence[str]) -> None:
        raise self._exc

    def restamp(self, levels: object) -> None:
        raise self._exc


def test_corruption_while_serving_marks_the_store_and_asks_for_a_restart(tmp_path: Path) -> None:
    path = _not_a_database(tmp_path)
    exc = _error_of(lambda: sqlite3.connect(path).execute("SELECT 1 FROM sqlite_master").fetchall())
    index = SearchIndex(tmp_path, _Schemas(), _Raising(path, exc))
    with pytest.raises(DerivedStoreDamagedError) as raised:
        index.apply(changed=["note.md"])
    assert raised.value.details == {"store": "search"}
    assert needs_rebuild(path)


def test_a_locked_store_while_serving_is_not_marked(tmp_path: Path) -> None:
    path = tmp_path / "search.sqlite"
    index = SearchIndex(tmp_path, _Schemas(), _Raising(path, sqlite3.OperationalError("database is locked")))
    with pytest.raises(sqlite3.OperationalError):
        index.apply(changed=["note.md"])
    assert not needs_rebuild(path)


def test_set_aside_moves_the_sqlite_wal_and_shm_too(tmp_path: Path) -> None:
    path = tmp_path / "search.sqlite"
    for name in ("search.sqlite", "search.sqlite-wal", "search.sqlite-shm"):
        (tmp_path / name).write_bytes(b"x")
    moved = set_aside(path)
    assert sorted(p.name.split(".corrupt-")[0] for p in moved) == ["search.sqlite", "search.sqlite-shm", "search.sqlite-wal"]
    assert not any((tmp_path / n).exists() for n in ("search.sqlite", "search.sqlite-wal", "search.sqlite-shm"))


def test_the_start_probe_finds_only_a_file_that_is_not_a_database(tmp_path: Path) -> None:
    assert unreadable(tmp_path / "derived" / "search.sqlite") is False  # absent
    store, _ = _built(tmp_path)
    assert unreadable(tmp_path / "derived" / "search.sqlite") is False
    store.close()
    assert unreadable(_not_a_database(tmp_path)) is True


class _HeldRead:
    """A connection whose next statement stops in the middle until released: a read in flight in a worker thread."""

    def __init__(self, real: sqlite3.Connection) -> None:
        self.real = real
        self.in_flight = threading.Event()
        self.release = threading.Event()

    def execute(self, sql: str, params: Sequence[object] = ()) -> sqlite3.Cursor:
        self.in_flight.set()
        assert self.release.wait(10)
        return self.real.execute(sql, params)

    def close(self) -> None:
        self.real.close()


def test_closing_waits_for_a_read_in_flight_and_a_later_read_fails_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Shutdown beside a find (a2kay-6x01.48, a2kay-6x01.38): closing a connection under a running statement crashes
    the process, so close waits for the statement; a read after it raises and touches nothing."""
    store, _ = _built(tmp_path)
    held: list[_HeldRead] = []
    open_reader = store._open_reader

    def hold_the_reader() -> Reader:
        real = open_reader()
        held.append(_HeldRead(real.conn))
        return Reader(held[0], real.lock)  # type: ignore[arg-type] — a stand-in connection that stops mid-statement

    monkeypatch.setattr(store, "_open_reader", hold_the_reader)
    seen: list[object] = []

    def read() -> None:
        try:
            seen.append(store.lex("R189", 10, visibility=FULL))
        except sqlite3.ProgrammingError as closed:  # its next statement, after the close: an error, not a crash
            seen.append(closed)

    reader = threading.Thread(target=read)
    reader.start()
    while not held:  # the reader thread has opened its connection
        time.sleep(0.001)
    assert held[0].in_flight.wait(10)
    closer = threading.Thread(target=store.close)
    closer.start()
    closer.join(timeout=0.3)  # a close that did not wait returns at once
    assert closer.is_alive()
    held[0].release.set()
    reader.join()
    closer.join()
    assert len(seen) == 1
    with pytest.raises(sqlite3.ProgrammingError):
        store.chunk(1)
