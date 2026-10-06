"""What gets embedded, in what order, and what a rebuild reuses (find-fuzzy-tier D9, D10).

Never loads the model: the embedder is a counting fake. The order is entities first, then
calls, then artifacts, then markdown no kind places — so the fuzzy tier answers about the
entities long before a large vault's documents are through. The cache sits beside the
index in its own file, so a rebuilt index embeds nothing it has embedded before.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components, init_vault
from a2kay.services.search import embed, fuzzy
from a2kay.services.search.index import SearchStore
from tests._vault import install_fixture_kinds

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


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
    monkeypatch.setattr(embed, "over_limit", lambda texts: [False] * len(texts))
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
    layout = init_vault("kay-test", vault_root=vault, config_root=config, pack="kernel")
    install_fixture_kinds(layout.ontology_dir)
    root = layout.vault_root
    # Written in the order the walk would NOT embed them in.
    _write(root, "Docs/zephyr-brief.md", "---\ntype: artifact\ntitle: Zephyr brief\n---\n# Scope\nThe relay brief.\n")
    _write(
        root,
        "Calls/2026/09/zephyr-sync.md",
        "---\ntype: call\ntitle: Zephyr sync\nrecorded_at: 2026-09-01T10:00:00\n---\nRobin Vale walked through the relay.\n",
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
    return {"call": 1, "artifact": 2, None: 3}.get(kind, 0)


def test_entities_embed_first_then_calls_then_artifacts_then_loose_markdown(tmp_path: Path) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    kinds = _kinds(c.search)

    assert {"note", "call", "artifact", None} <= set(kinds)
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
    """Nothing is cut at the short limit: a longer chunk goes to the long embedder, and is
    cached under the long model's name, so a vector the short limit truncated is never reused."""
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    c.search.embed_pending()
    cache = c.search.cache
    assert cache is not None

    assert [t for t in long_model.texts if "quorvex" in t] == long_model.texts != []
    assert not [t for t in model.texts if "quorvex" in t]
    long_text = long_model.texts[0]
    assert cache.get(embed.LONG_MODEL_NAME, [long_text]) != [None]
    assert cache.get(embed.MODEL_NAME, [long_text]) == [None]
    assert c.search._conn.execute("SELECT count(*) FROM search_chunks WHERE emb IS NULL").fetchone()[0] == 0
