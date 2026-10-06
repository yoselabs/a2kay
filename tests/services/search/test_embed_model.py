"""a2kay's embedding model on the shelf's GGUF backend (services/search/embed.py).

The backend's own contract (pooling, truncation, the lock, fail-loud) is tested in the
shelf's ``anyembed``. These check a2kay's *choice* — bge-m3 Q8_0, CLS, 1024-d, one
encoding for documents and queries — and that a process which embedded exits cleanly.
They run only when the baked GGUF file is in the local Hugging Face cache.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed


def _need_model() -> None:
    try:
        embed._embedder.resolve()
    except Exception as exc:  # noqa: BLE001 — any failure to find the file means "not baked here"
        pytest.skip(f"bge-m3 GGUF not in the local Hugging Face cache: {exc}")


def _cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


@pytest.mark.model
def test_bge_m3_unit_vectors_and_query_document_parity() -> None:
    _need_model()
    doc = embed.embed_documents(["The token bucket smooths bursty request rates.", "Сметана и творог."])
    query = embed.embed_query("The token bucket smooths bursty request rates.")
    assert all(len(v) == embed.EMBED_DIM for v in [*doc, query])
    assert all(math.isclose(sum(x * x for x in v), 1.0, rel_tol=1e-3) for v in [*doc, query])
    # One pooling on both sides: the same text is the same vector.
    assert _cos(doc[0], query) > 0.9999
    assert _cos(doc[0], doc[1]) < 0.9


@pytest.mark.model
def test_bge_m3_truncates_a_long_text() -> None:
    _need_model()
    (vector,) = embed.embed_documents([" ".join(["alpha beta gamma delta"] * 400)])
    assert len(vector) == embed.EMBED_DIM


@pytest.mark.model
def test_a_text_over_the_short_limit_is_counted_and_embedded_whole() -> None:
    """Counted from the vocabulary alone, a long text is routed to the long embedder, which
    reads what the short one would cut: its vector differs from the truncated one."""
    _need_model()
    head = " ".join(["alpha beta gamma delta"] * 200)
    long_text = head + " " + " ".join(["сметана творог"] * 200)
    assert embed.over_limit([long_text, "a short note"]) == [True, False]
    (whole,) = embed.embed_long_documents([long_text])
    (cut,) = embed.embed_documents([long_text])
    assert len(whole) == embed.EMBED_DIM
    assert _cos(whole, cut) < 0.99


@pytest.mark.model
def test_a_process_that_embedded_exits_cleanly() -> None:
    _need_model()
    script = (
        "from a2kay.services.search import embed\n"
        "embed.embed_documents(['one', 'two'])\n"  # the model stays loaded: freed at exit, not by teardown
    )
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert "GGML_ASSERT" not in done.stderr
    assert "Exception ignored" not in done.stderr


def test_a_missing_model_surfaces_as_a_missing_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    from anyembed import LlamaCppEmbedder  # noqa: PLC0415

    absent = LlamaCppEmbedder(model_id=embed.MODEL_NAME, dim=embed.EMBED_DIM, repo_id="definitely-not/a-real-repo-xyz", filename="m.gguf")
    monkeypatch.setattr(embed, "_embedder", absent)
    with pytest.raises(SearchAssetMissingError) as err:
        embed.embed_query("x")
    assert err.value.details == {"asset": "embedding_model"}
