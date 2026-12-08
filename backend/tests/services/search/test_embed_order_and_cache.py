"""What gets embedded, in what order, and what a rebuild reuses (find-fuzzy-tier D9, D10).

Never loads the model: the embedder is a counting fake. The order is entities first, then
calls, then docs, then markdown no kind places — so the fuzzy tier answers about the
entities long before a large vault's documents are through. The cache sits beside the
index in its own file, so a rebuilt index embeds nothing it has embedded before.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components, init_vault
from a2kay.services.search import embed, fuzzy
from a2kay.services.search.index import BUILT_MARKER, SCHEMA_VERSION, SearchStore
from a2kay.services.search.index.chunk_rows import note_recency
from a2kay.services.search.warm import embed_batch
from tests._vault import install_fixture_kinds

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.services.search.index.vectors import Coverage


class _Counting:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def __call__(self, texts: list[str]) -> list[list[float]]:
        self.texts.extend(texts)
        return [[b / 255.0 for b in hashlib.sha256(t.encode()).digest()] * (embed.EMBED_DIM // 32) for t in texts]


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> _Counting:
    counting = _Counting()
    monkeypatch.setattr(embed, "embed_documents", counting)
    return counting


@pytest.fixture
def long_model(monkeypatch: pytest.MonkeyPatch, model: _Counting) -> _Counting:
    """The long embedder, with every text that names the quorvex relay over the short limit."""
    counting = _Counting()
    monkeypatch.setattr(embed, "embed_long_documents", counting)
    monkeypatch.setattr(embed, "over_limit", lambda texts: ["quorvex" in t for t in texts])
    return counting


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _components(tmp_path: Path) -> Components:
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_vault("kay-test", vault_root=vault, config_root=config, plugin="kernel")
    install_fixture_kinds(layout.ontology_dir)
    root = layout.vault_root
    # Written in the order the walk would NOT embed them in.
    _write(root, "Docs/zephyr-brief.md", "---\ntype: doc\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    _write(
        root,
        "Conversations/2026/09/zephyr-sync.md",
        "---\ntype: conversation\ntitle: Zephyr sync\nstarted_at: 2026-09-01T10:00:00\n---\nRobin Vale walked through the relay.\n",
    )
    _write(root, "loose-notes.md", "Loose words about the relay, under no kind.\n")
    _write(root, "Notes/zephyr-notes.md", "---\ntype: note\ntitle: Zephyr notes\n---\n# Relay\nThe quorvex relay.\n")
    return build_components("kay-test", vault_root=vault, config_root=config)


def _kinds(store: SearchStore, n: int = 100) -> list[str | None]:
    out: list[str | None] = []
    for p in store.pending(n):
        row = store.chunk(p.cid)
        assert row is not None
        out.append(row["type_"])
    return out


def _rank(kind: str | None) -> int:
    return {"conversation": 1, "doc": 2, None: 3}.get(kind, 0)


def test_entities_embed_first_then_calls_then_docs_then_loose_markdown(tmp_path: Path) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    kinds = _kinds(c.search)

    assert {"note", "conversation", "doc", None} <= set(kinds)
    assert [_rank(k) for k in kinds] == sorted(_rank(k) for k in kinds)


def test_a_chunk_is_embedded_under_its_context_header(tmp_path: Path) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    texts = [p.text for p in c.search.pending(100)]

    assert fuzzy.SETTINGS.ctx_prefix is True
    assert "note · Zephyr notes · Relay\n# Relay\nThe quorvex relay." in texts


def test_the_cache_is_its_own_file_beside_the_index(tmp_path: Path) -> None:
    c = _components(tmp_path)

    assert c.layout.embed_cache.parent == c.layout.search_db.parent
    assert c.layout.embed_cache != c.layout.search_db
    assert c.search.cache is not None
    assert c.search.cache.path == c.layout.embed_cache


def test_a_rebuilt_index_embeds_nothing_it_embedded_before(tmp_path: Path, model: _Counting) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    first = c.search.embed_pending()
    vectors = {r[0]: r[1] for r in c.search._conn.execute("SELECT body, emb FROM search_chunks")}
    computed = len(model.texts)

    c.search.build(c.layout.vault_root, c.ontology.schemas)  # a rebuild: every vector is gone from the index
    again = c.search.embed_pending()

    assert first == again > 0
    assert len(model.texts) == computed  # all from the cache
    assert {r[0]: r[1] for r in c.search._conn.execute("SELECT body, emb FROM search_chunks")} == vectors


def test_a_new_index_file_still_reads_the_cache(tmp_path: Path, model: _Counting) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    computed = len(model.texts)
    c.search.close()

    # The index damaged and set aside: a fresh file, the same cache.
    c.layout.search_db.unlink()
    fresh = SearchStore.open(c.layout.search_db, cache=c.layout.embed_cache)
    fresh.build(c.layout.vault_root, c.ontology.schemas)
    fresh.embed_pending()
    fresh.close()

    assert len(model.texts) == computed


def test_a_full_pass_prunes_what_the_vault_no_longer_has(tmp_path: Path, model: _Counting) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    cache = c.search.cache
    assert cache is not None
    before = len(cache)

    (c.layout.vault_root / "loose-notes.md").unlink()
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()

    assert len(cache) == before - 1


def test_an_edit_after_the_pass_prunes_nothing(tmp_path: Path, model: _Counting) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    cache = c.search.cache
    assert cache is not None
    before = len(cache)

    _write(c.layout.vault_root, "Notes/zephyr-notes.md", "---\ntype: note\ntitle: Zephyr notes\n---\n# Relay\nThe new relay.\n")
    c.search.update_file(c.layout.vault_root, "Notes/zephyr-notes.md", c.ontology.schemas)
    c.search.embed_pending()

    assert len(cache) == before + 1  # the old text's vector stays until the next full pass


def test_an_in_memory_index_has_no_cache(model: _Counting) -> None:
    store = SearchStore.open(":memory:")
    assert store.cache is None
    store.close()


def test_a_chunk_over_the_token_limit_is_embedded_whole_by_the_long_embedder(
    tmp_path: Path, model: _Counting, long_model: _Counting
) -> None:
    """Nothing is cut at the short limit: a longer chunk goes to the long embedder. One model,
    one cache name: both instances give a text that fits the short limit the same vector."""
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    cache = c.search.cache
    assert cache is not None

    assert [t for t in long_model.texts if "quorvex" in t] == long_model.texts != []
    assert not [t for t in model.texts if "quorvex" in t]
    long_text = long_model.texts[0]
    assert cache.get(embed.MODEL_NAME, [long_text]) != [None]
    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE emb IS NULL").fetchone()[0] == 0


# --- newest first within a kind, and the skip list (ADR 0073 clause 4, a2kay-6x01.35.3) ---------


def _notes_vault(tmp_path: Path, mtimes: dict[str, float]) -> Components:
    """Fresh vault with one undated ``note`` per name; each file's mtime is its recency (a clone gives none better)."""
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_vault("kay-test", vault_root=vault, config_root=config, plugin="kernel")
    install_fixture_kinds(layout.ontology_dir)
    for name, mtime in mtimes.items():
        _write(layout.vault_root, f"Notes/{name}.md", f"---\ntype: note\ntitle: {name}\n---\n# Relay\nThe {name} relay.\n")
        os.utime(layout.vault_root / f"Notes/{name}.md", (mtime, mtime))
    c = build_components("kay-test", vault_root=vault, config_root=config)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    return c


def _embed_in_batches(c: Components, batch: int = 2, *, between: Callable[[int], None] | None = None) -> list[str]:
    """The files in the order their chunks are embedded, one ``embed_batch`` of ``batch`` at a time."""
    seen: list[str] = []
    step = 0
    while todo := c.search.pending(batch):
        for p in todo:
            row = c.search.chunk(p.cid)
            assert row is not None
            if not seen or seen[-1] != row["file"]:
                seen.append(row["file"])
        assert asyncio.run(embed_batch(c.search, c.write_scope, batch)) == len(todo)
        step += 1
        if between is not None:
            between(step)
    return seen


@pytest.mark.usefixtures("model")
def test_pending_chunks_come_newest_first_by_modified_time(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 400, "charlie": 200, "delta": 300})

    order = _embed_in_batches(c)

    assert order == ["Notes/bravo.md", "Notes/delta.md", "Notes/charlie.md", "Notes/alpha.md"]


@pytest.mark.usefixtures("model")
def test_a_date_in_the_file_outranks_its_modified_time(tmp_path: Path) -> None:
    """A clone stamps every file with the checkout time, so a note's own dates (``created``, ``updated``) come first."""
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 200, "charlie": 300})
    root = c.layout.vault_root
    _write(root, "Notes/old-dated.md", "---\ntype: note\ntitle: Old dated\ncreated: 2026-01-01\n---\n# Relay\nThe old relay.\n")
    _write(root, "Notes/new-dated.md", "---\ntype: note\ntitle: New dated\ncreated: 2026-10-01\n---\n# Relay\nThe new relay.\n")
    for rel in ("Notes/old-dated.md", "Notes/new-dated.md"):
        os.utime(root / rel, (1.0, 1.0))  # the checkout time: older than everything
    c.search.build(root, c.ontology.schemas)

    order = _embed_in_batches(c)

    assert order == ["Notes/new-dated.md", "Notes/old-dated.md", "Notes/charlie.md", "Notes/bravo.md", "Notes/alpha.md"]


@pytest.mark.usefixtures("model")
def test_a_note_edited_mid_pass_jumps_the_queue_on_the_next_batch(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 200, "charlie": 300, "delta": 400})

    def edit_after_first_batch(step: int) -> None:
        if step == 1:  # delta's chunks (the newest) are through; the oldest, alpha, is edited now
            _write(c.layout.vault_root, "Notes/alpha.md", "---\ntype: note\ntitle: alpha\n---\n# Relay\nThe edited alpha relay.\n")
            os.utime(c.layout.vault_root / "Notes/alpha.md", (900, 900))
            c.search.update_file(c.layout.vault_root, "Notes/alpha.md", c.ontology.schemas)

    order = _embed_in_batches(c, between=edit_after_first_batch)

    assert order[0] == "Notes/delta.md"
    assert order[1] == "Notes/alpha.md"  # ahead of charlie and bravo, which were already newer than its old stamp


@pytest.mark.usefixtures("model")
def test_semantic_stays_partial_until_nothing_is_pending(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 200})
    assert c.search.semantic() == "off"
    states: list[str | None] = []

    _embed_in_batches(c, between=lambda _step: states.append(c.search.semantic()))

    assert set(states[:-1]) == {"partial"}
    assert states[-1] is None
    assert not c.search.pending(1)


@pytest.mark.usefixtures("model")
def test_a_skipped_kind_is_never_embedded_and_does_not_hold_semantic_partial(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100})
    _write(c.layout.vault_root, "Docs/zephyr-brief.md", "---\ntype: doc\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.skip_kinds = frozenset({"doc"})

    order = _embed_in_batches(c)

    assert order == ["Notes/alpha.md"]
    skipped = c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE type = 'doc' AND emb IS NULL").fetchone()[0]
    assert skipped > 0
    assert c.search.semantic() is None  # a deliberate skip is not a gap
    assert c.search._conn.execute("SELECT count(*) FROM search_fts WHERE search_fts MATCH 'brief'").fetchone()[0] > 0


@pytest.mark.usefixtures("model")
def test_coverage_counts_pending_then_partial_then_none_and_skipped_kinds_apart(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 200})
    _write(c.layout.vault_root, "Docs/zephyr-brief.md", "---\ntype: doc\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.skip_kinds = frozenset({"doc"})
    docs = c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE type = 'doc'").fetchone()[0]

    start = c.search.coverage()
    assert (start.embedded, start.skipped, start.pending, start.percent) == (0, docs, start.total - docs, 0)

    midway: list[Coverage] = []
    _embed_in_batches(c, between=lambda step: midway.append(c.search.coverage()) if step == 1 else None)
    assert (midway[0].embedded, midway[0].pending) == (2, start.pending - 2)
    assert 0 < midway[0].percent < 100
    done = c.search.coverage()
    assert (done.embedded, done.skipped, done.pending, done.percent) == (done.total - docs, docs, 0, 100)
    assert done.total == start.total


def test_the_vaults_embed_skip_setting_reaches_the_search_store(tmp_path: Path) -> None:
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_vault("kay-test", vault_root=vault, config_root=config, plugin="kernel")
    _write(layout.vault_root, ".a2kay/config.yml", "embed_skip: [doc]\n")

    c = build_components("kay-test", vault_root=vault, config_root=config)

    assert c.search.skip_kinds == frozenset({"doc"})


def test_an_index_built_before_recency_rebuilds_and_embeds_nothing(tmp_path: Path, model: _Counting) -> None:
    """The schema bump rebuilds the lexical index; every vector comes back from the embed cache."""
    c = _notes_vault(tmp_path, {"alpha": 100, "bravo": 200})
    c.search.embed_pending()
    computed = len(model.texts)
    assert computed > 0
    old_marker = BUILT_MARKER.replace(f":{embed.EMBED_DIM}:{SCHEMA_VERSION}:", f":{embed.EMBED_DIM}:8:", 1)  # before recency
    assert old_marker != BUILT_MARKER
    with c.search._write() as con:
        con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built', ?)", [old_marker])
    assert not c.search.is_built()

    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()

    assert len(model.texts) == computed
    assert c.search._conn.execute("SELECT min(recency) FROM search_chunks").fetchone()[0] > 0
    assert c.search.semantic() is None


def _conversation_schema(tmp_path: Path):
    c = _components(tmp_path)
    return c.ontology.schemas["conversation"]


def test_recency_is_capped_at_now(tmp_path: Path) -> None:
    """A due or scheduled date in the future must not pin a note first."""
    schema = _conversation_schema(tmp_path)
    file = tmp_path / "n.md"
    file.write_text("x", encoding="utf-8")
    before = time.time()

    future = note_recency(file, {"started_at": "2099-01-01T00:00:00", "updated": "2098-01-01"}, schema)

    assert future <= time.time()
    assert future >= before - 1


@pytest.mark.parametrize(
    "frontmatter",
    [
        {"started_at": "not a date"},
        {"started_at": ["2026-09-01", "2026-09-02"]},
        {"started_at": "2026-09/2026-10"},
        {"started_at": {"from": "2026-09-01"}},
        {},
    ],
    ids=["bad", "list", "range", "mapping", "none"],
)
def test_an_unreadable_time_falls_back_to_the_files_modified_time(tmp_path: Path, frontmatter: dict[str, object]) -> None:
    schema = _conversation_schema(tmp_path)
    file = tmp_path / "n.md"
    file.write_text("x", encoding="utf-8")
    os.utime(file, (1234.0, 1234.0))

    assert note_recency(file, frontmatter, schema) == 1234.0


def test_a_naive_date_is_read_as_utc_and_a_later_updated_wins(tmp_path: Path) -> None:
    schema = _conversation_schema(tmp_path)
    file = tmp_path / "n.md"
    file.write_text("x", encoding="utf-8")
    naive = datetime.fromisoformat("2026-09-01T10:00:00")

    assert note_recency(file, {"started_at": naive}, schema) == datetime(2026, 9, 1, 10, 0, 0, tzinfo=UTC).timestamp()
    assert note_recency(file, {"started_at": naive, "updated": "2026-09-05"}, schema) == datetime(2026, 9, 5, tzinfo=UTC).timestamp()


@pytest.mark.usefixtures("model")
def test_a_note_under_no_kind_is_ordered_by_its_frontmatter_date_before_its_modified_time(tmp_path: Path) -> None:
    c = _notes_vault(tmp_path, {"alpha": 100})
    root = c.layout.vault_root
    _write(root, "loose-old.md", "---\ncreated: 2026-01-01\n---\nLoose words.\n")
    _write(root, "loose-new.md", "---\ncreated: 2026-10-01\n---\nOther words.\n")
    for rel in ("loose-old.md", "loose-new.md"):
        os.utime(root / rel, (1.0, 1.0))
    c.search.build(root, c.ontology.schemas)

    order = _embed_in_batches(c)

    assert order == ["Notes/alpha.md", "loose-new.md", "loose-old.md"]  # the kind rank first, then the file's own date


@pytest.mark.usefixtures("model")
def test_skipping_a_kind_keeps_its_cached_vectors_through_a_rebuild(tmp_path: Path, model: _Counting) -> None:
    """Un-skipping is then free: the pass that settles the cache counts a skipped chunk's text as used."""
    c = _notes_vault(tmp_path, {"alpha": 100})
    _write(c.layout.vault_root, "Docs/zephyr-brief.md", "---\ntype: doc\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    cache = c.search.cache
    assert cache is not None
    cached, computed = len(cache), len(model.texts)

    c.search.skip_kinds = frozenset({"doc"})
    time.sleep(0.01)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    assert len(cache) == cached  # nothing pruned

    c.search.skip_kinds = frozenset()
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    assert len(model.texts) == computed  # the doc came back from the cache


@pytest.mark.usefixtures("model")
def test_embed_pending_and_a_reindex_honour_the_skip_list(tmp_path: Path) -> None:
    """`admin reindex` only rewrites rows (``update_files``); vectors come from ``pending``, which every pass reads."""
    c = _notes_vault(tmp_path, {"alpha": 100})
    _write(c.layout.vault_root, "Docs/zephyr-brief.md", "---\ntype: doc\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    c.search.skip_kinds = frozenset({"doc"})
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    c.search.embed_pending()
    c.search.update_files(c.layout.vault_root, ["Docs/zephyr-brief.md", "Notes/alpha.md"], c.ontology.schemas)
    c.search.embed_pending()

    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE type = 'doc' AND emb IS NOT NULL").fetchone()[0] == 0
    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE type = 'note' AND emb IS NULL").fetchone()[0] == 0
    assert c.search.semantic() is None


def test_an_embed_skip_naming_no_declared_kind_is_warned_not_ignored(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_vault("kay-test", vault_root=vault, config_root=config, plugin="kernel")
    _write(layout.vault_root, ".a2kay/config.yml", "embed_skip: [doc, jrnl, inbxo]\n")

    with caplog.at_level(logging.WARNING):
        c = build_components("kay-test", vault_root=vault, config_root=config)

    assert c.search.skip_kinds == frozenset({"doc", "jrnl", "inbxo"})
    warnings = [r.getMessage() for r in caplog.records if "embed_skip" in r.getMessage()]
    assert len(warnings) == 1
    assert warnings[0].endswith("embed_skip names no declared kind: inbxo, jrnl")


_TWO_SECTIONS = "---\ntype: note\ntitle: {title}\n---\n## Tides\nThe tide tables are {tides}.\n\n## Cranes\nTwo cranes are down.\n"


def _two_section_vault(tmp_path: Path) -> Components:
    c = _notes_vault(tmp_path, {"alpha": 100})
    _write(c.layout.vault_root, "Notes/harbor.md", _TWO_SECTIONS.format(title="Harbor", tides="wrong"))
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    assert c.search.semantic() is None
    return c


def test_a_reindex_slice_keeps_every_vector_whose_text_did_not_change(tmp_path: Path, model: _Counting) -> None:
    """`admin reindex` rewrites the rows of every file (``update_files``): semantic never leaves ``None``."""
    c = _two_section_vault(tmp_path)
    model.texts.clear()
    states: list[str | None] = []

    for rel in ("Notes/alpha.md", "Notes/harbor.md"):
        c.search.update_files(c.layout.vault_root, [rel], c.ontology.schemas)
        states.append(c.search.semantic())
    c.search.embed_pending()

    assert states == [None, None]
    assert model.texts == []
    assert c.search.coverage().pending == 0


def test_a_changed_section_loses_its_vector_and_its_siblings_keep_theirs(tmp_path: Path, model: _Counting) -> None:
    c = _two_section_vault(tmp_path)
    model.texts.clear()

    _write(c.layout.vault_root, "Notes/harbor.md", _TWO_SECTIONS.format(title="Harbor", tides="fixed"))
    c.search.update_files(c.layout.vault_root, ["Notes/harbor.md"], c.ontology.schemas)

    assert [p.body for p in c.search.pending(10)] == ["## Tides\nThe tide tables are fixed."]
    c.search.embed_pending()
    assert len(model.texts) == 1


def test_a_changed_context_header_loses_the_vector_of_every_chunk_it_heads(tmp_path: Path, model: _Counting) -> None:
    """A retitle (or a kind change) alters the header, so the text, so the vector; other notes are untouched."""
    c = _two_section_vault(tmp_path)
    model.texts.clear()

    _write(c.layout.vault_root, "Notes/harbor.md", _TWO_SECTIONS.format(title="Dock", tides="wrong"))
    c.search.update_files(c.layout.vault_root, ["Notes/alpha.md", "Notes/harbor.md"], c.ontology.schemas)

    assert {c.search.chunk(p.cid)["file"] for p in c.search.pending(10)} == {"Notes/harbor.md"}  # type: ignore[index]
    c.search.embed_pending()
    assert len(model.texts) == 3  # the title chunk and both sections
    assert all("Dock" in t for t in model.texts)


def test_a_fill_started_before_a_retitle_does_not_land_on_the_retitled_chunk(tmp_path: Path, model: _Counting) -> None:
    """The body is unchanged, the header is not: a vector computed for the old header is not the new chunk's."""
    c = _notes_vault(tmp_path, {"alpha": 100})
    todo = [p for p in c.search.pending(10) if p.body.startswith("# Relay")]
    assert todo
    vectors = c.search.vectors(todo)  # the fill is in flight: computed, not yet stored

    _write(c.layout.vault_root, "Notes/alpha.md", "---\ntype: note\ntitle: Renamed\n---\n# Relay\nThe alpha relay.\n")
    c.search.update_files(c.layout.vault_root, ["Notes/alpha.md"], c.ontology.schemas)
    c.search.fill([(p.cid, p.text, vectors[i]) for i, p in enumerate(todo)])

    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE title = 'Renamed'").fetchone() != (0,)
    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE title = 'Renamed' AND emb IS NOT NULL").fetchone() == (0,)
