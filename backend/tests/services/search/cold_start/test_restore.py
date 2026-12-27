from __future__ import annotations

import asyncio
import itertools
from typing import TYPE_CHECKING

from a2kay.services.search import embed, rerank
from a2kay.services.search import warm as search_warm
from a2kay.services.search.index import SearchStore
from a2kay.services.search.warm import make_search_warm_service
from tests._helpers import run
from tests.services.search._warm_support import components, fake_documents, fake_vector, poll

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    import pytest

    from a2kay.app import Components
    from a2kay.core.sliced import Breather
    from a2kay.services.search.index.vectors import CachedSlice

from tests.services.search.cold_start._helpers import _counting, _drive_until

_BULK = 3000


_SLICE = 500


def _bulk_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, cached: Callable[[int], bool]) -> tuple[Components, list[int]]:
    """An index of ``_BULK`` one-sentence chunks of one kind, newest last-numbered; the embed cache holds the vector of every
    chunk ``cached`` says. Returns the components and the numbers of the texts the model is asked to compute."""
    c = components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    rows = [
        (f"note/b{i}", "note", f"Notes/b{i}.md", 1, f"Fictional harbor remark number {i:05d}.", f"B{i}", float(i)) for i in range(_BULK)
    ]
    with c.search._write() as con:
        con.execute("DELETE FROM search_chunks")  # only the numbered chunks below
        con.executemany("INSERT INTO search_chunks(node_uri, type, file, line, body, title, recency) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    everything = c.search.pending(_BULK + 10)
    kept = [p.text for p in everything if cached(int(p.body.split()[-1].rstrip(".")))]
    assert c.search.cache is not None
    c.search.cache.put(embed.MODEL_NAME, kept, fake_documents(kept))
    computed: list[int] = []
    monkeypatch.setattr(
        embed, "embed_documents", lambda texts: computed.extend(int(t.split()[-1].rstrip(".")) for t in texts) or fake_documents(texts)
    )
    monkeypatch.setattr(embed, "embed_query", fake_vector)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    monkeypatch.setattr(search_warm, "RESTORE_SLICE", _SLICE)
    search_warm.reset_state()
    return c, computed


def test_a_rebuilt_index_with_a_whole_cache_is_restored_in_a_few_steps_with_no_model_call_and_the_loop_keeps_turning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    turns = [0]
    seen_at: list[int] = []
    real = c.search.cached_vectors

    def watched(limit: int, offset: int = 0, breather: Breather | None = None) -> CachedSlice:
        seen_at.append(turns[0])
        return real(limit, offset, breather)

    monkeypatch.setattr(c.search, "cached_vectors", watched)

    async def _drive() -> None:
        async def ticker() -> None:
            while True:
                turns[0] += 1
                await asyncio.sleep(0)

        beat = asyncio.create_task(ticker())
        task = asyncio.create_task(make_search_warm_service(c, settle=60.0, tick=0.01)(None))
        try:
            await poll(lambda: not c.search.pending(1))
        finally:
            for t in (task, beat):
                t.cancel()
            await asyncio.gather(task, beat, return_exceptions=True)

    run(_drive())

    assert computed == []  # the model computed nothing, and the 60 s settle that guards the polite pass was never waited
    assert c.search.semantic() is None
    assert 1 <= len(seen_at) <= _BULK // _SLICE + 2  # a handful of steps, not one per two chunks
    assert all(b > a for a, b in itertools.pairwise(seen_at))  # the loop turned between every two steps
    run(search_warm._pass.refresh(c.search))
    shown = search_warm.status([])["coverage"]
    assert (shown["percent"], shown["pending"]) == (100, 0)  # type: ignore[index]


def test_a_half_cached_index_restores_the_cached_half_first_and_embeds_the_rest_in_small_batches_newest_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda i: i % 2 == 0)
    pending_at_first_compute: list[int] = []
    batches: list[int] = []
    model_documents = embed.embed_documents

    def documents(texts: list[str]) -> list[list[float]]:
        if not batches:
            pending_at_first_compute.append(len(c.search.pending(_BULK)))
        batches.append(len(texts))
        return model_documents(texts)

    monkeypatch.setattr(embed, "embed_documents", documents)

    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0), lambda: not c.search.pending(1) and len(batches) > 0)

    assert pending_at_first_compute == [_BULK // 2]  # every cached chunk was back before the model computed its first text
    assert len(computed) == _BULK // 2
    assert all(i % 2 == 1 for i in computed)
    assert computed == sorted(computed, reverse=True)  # the newest of the rest first
    assert max(batches) <= search_warm.BACKGROUND_BATCH


def test_a_find_that_is_running_holds_back_the_cache_restore_until_it_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")

    async def _drive() -> None:
        task = asyncio.create_task(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0)(None))
        try:
            with c.retrieval.finds.running():
                await asyncio.sleep(0.3)  # a window in which a step would have run were nothing holding it back
                assert steps == []
            await poll(lambda: not c.search.pending(1))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())
    assert steps


def test_a_changed_chunk_text_is_not_given_the_cached_vector_of_its_old_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    got = c.search.cached_vectors(10)
    rows = got.rows
    assert got.looked == len(rows) == 10
    with c.search._write() as con:  # the text changes between the read and the store
        con.execute("UPDATE search_chunks SET body = 'Edited fictional remark.' WHERE cid = ?", [rows[0][0]])

    c.search.fill(rows)

    assert c.search.pending(1)[0].cid == rows[0][0]  # still waiting for a vector of its new text
    assert len(c.search.pending(_BULK)) == _BULK - 9


def test_a_restore_whose_fill_keeps_refusing_still_ends_and_leaves_the_chunks_to_the_polite_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")
    real = c.search.fill
    monkeypatch.setattr(search_warm, "RESTORE_GIVE_UP", 10**6)  # the progress rule alone must end it, not the cold-cache exit
    monkeypatch.setattr(c.search, "fill", lambda rows: 0 if len(rows) > search_warm.BACKGROUND_BATCH else real(rows))

    run(asyncio.wait_for(search_warm.restore_cached(c, 0.0), 30))  # a restore that spins on the same rows never returns

    assert len(steps) <= _BULK // _SLICE + 1
    assert len(c.search.pending(_BULK + 1)) == _BULK  # nothing landed, nothing lost: all wait for the polite pass


def test_a_cold_cache_is_given_up_after_two_steps_and_the_polite_pass_then_embeds_everything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: False)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")
    pendings = _counting(monkeypatch, SearchStore, "pending")

    run(search_warm.restore_cached(c, 0.0))

    assert len(steps) == search_warm.RESTORE_GIVE_UP  # not the whole index walked for nothing
    assert len(pendings) <= search_warm.RESTORE_GIVE_UP + 1
    assert len(c.search.pending(_BULK + 1)) == _BULK
    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0), lambda: not c.search.pending(1))
    assert len(computed) == _BULK


def test_a_damaged_or_wrong_sized_cache_row_is_skipped_and_the_good_rows_around_it_are_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anyembed.cache import _hash  # noqa: PLC0415 — the cache's own key, to reach one row

    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    assert c.search.cache is not None
    first, second = c.search.pending(2)
    _ = c.search.cache._conn.execute(
        "UPDATE embedding_cache SET vector = x'0102' WHERE model_id = ? AND text_hash = ?", [embed.MODEL_NAME, _hash(first.text)]
    )
    c.search.cache.put(embed.MODEL_NAME, [second.text], [[0.5, 0.5, 0.5]])  # a vector of another dimension

    run(search_warm.restore_cached(c, 0.0))

    assert {p.cid for p in c.search.pending(_BULK)} == {first.cid, second.cid}  # only the two bad ones wait
