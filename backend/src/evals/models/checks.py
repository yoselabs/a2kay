from __future__ import annotations

import math
import os
import subprocess
import sys

from a2kay.services.search import embed, model_cache, rerank
from a2kay.services.search.model_cache import ModelCache


def _cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_a_real_pull_leaves_both_models_loadable_offline_at_their_pins() -> None:
    cache = ModelCache.from_env()
    cache.pull()
    assert cache.missing() == []
    probe = (
        "from a2kay.services.search import embed, rerank\n"
        "for key in rerank.MODELS:\n"
        "    rerank.LocalReranker(rerank.MODELS[key]).load()\n"
        "print(embed._embedder.resolve())\n"
    )
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    env.pop(embed.FAKE_MODELS_ENV, None)
    run = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=env, check=False, timeout=300)
    assert run.returncode == 0, run.stderr
    assert f"snapshots/{model_cache.EMBED_REVISION}/" in run.stdout


def test_unit_vectors_with_queries_prompted_apart_from_documents() -> None:
    doc = embed.embed_documents(["The token bucket smooths bursty request rates.", "Сметана и творог."])
    query = embed.embed_query("The token bucket smooths bursty request rates.")
    assert all(len(v) == embed.EMBED_DIM for v in [*doc, query])
    assert all(math.isclose(sum(x * x for x in v), 1.0, rel_tol=1e-3) for v in [*doc, query])
    assert _cos(doc[0], query) > _cos(doc[1], query)
    assert _cos(doc[0], doc[1]) < 0.9


def test_the_same_text_as_a_query_lands_close_to_its_passage_not_on_it() -> None:
    (passage,) = embed.embed_documents(["token bucket"])
    query = embed.embed_query("token bucket")
    assert 0.5 < _cos(query, passage) < 0.9999


def test_a_query_finds_its_passage_across_english_and_russian() -> None:
    texts = ["Sour cream and cottage cheese.", "Сметана и творог.", "The token bucket smooths bursty request rates."]
    en, ru, other = embed.embed_documents(texts)
    query = embed.embed_query("сметана")
    assert _cos(query, ru) > _cos(query, other)
    assert _cos(query, en) > _cos(query, other)


def test_a_long_text_still_embeds() -> None:
    (vector,) = embed.embed_documents([" ".join(["alpha beta gamma delta"] * 400)])
    assert len(vector) == embed.EMBED_DIM


def test_a_text_over_the_short_limit_is_counted_and_embedded_whole() -> None:
    head = " ".join(["alpha beta gamma delta"] * 200)
    long_text = head + " " + " ".join(["сметана творог"] * 200)
    assert embed.over_limit([long_text, "a short note"]) == [True, False]
    (whole,) = embed.embed_long_documents([long_text])
    (cut,) = embed.embed_documents([long_text])
    assert len(whole) == embed.EMBED_DIM
    assert _cos(whole, cut) < 0.99


def test_a_process_that_embedded_exits_cleanly() -> None:
    script = "from a2kay.services.search import embed\nembed.embed_documents(['one', 'two'])\n"
    env = dict(os.environ)
    env.pop(embed.FAKE_MODELS_ENV, None)
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=env, timeout=300, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "GGML_ASSERT" not in done.stderr
    assert "Exception ignored" not in done.stderr


_PASSAGES = [
    "Robin Vale planted tomatoes along the south fence at Acme.",
    "The token bucket refills at a fixed rate, so a burst may spend what has accumulated and no more.",
    "Сметану и творог хранят в холодильнике не дольше недели.",
]


def test_the_reranker_puts_the_answering_passage_first_in_english_and_russian() -> None:
    passages = _PASSAGES
    en = rerank.score("how does a token bucket limit bursts?", passages)
    ru = rerank.score("сколько хранить творог?", passages)
    assert max(range(3), key=en.__getitem__) == 1
    assert max(range(3), key=ru.__getitem__) == 2
    assert all(0.0 < x < 1.0 for x in [*en, *ru])
    assert en[1] > 0.5 > en[0]


def test_the_first_stage_puts_the_answering_passage_first_in_english_and_russian() -> None:
    first = "mmarco-mminilm"
    en = rerank.score("how does a token bucket limit bursts?", _PASSAGES, first)
    ru = rerank.score("сколько хранить творог?", _PASSAGES, first)
    assert max(range(3), key=en.__getitem__) == 1
    assert max(range(3), key=ru.__getitem__) == 2
    assert rerank.MODELS[first].graph_file() == model_cache.FIRST_GRAPHS[rerank.arch()].name
