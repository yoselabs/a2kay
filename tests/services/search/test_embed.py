"""a2kay's embedding model on the shelf's GGUF backend (services/search/embed.py), without its weights.

What the model embeds (the prompts, the 768-d unit vectors, the long embedder, a clean exit)
needs the real weights: those checks are the `models` eval (`evals/models/`, `just eval models`).
"""

from __future__ import annotations

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed


def test_a_missing_model_surfaces_as_a_missing_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real embed path, not the suite's fake: it loads nothing, the repo is absent (offline, no download)."""
    from anyembed import LlamaCppEmbedder  # noqa: PLC0415

    monkeypatch.delenv(embed.FAKE_MODELS_ENV)
    absent = LlamaCppEmbedder(model_id=embed.MODEL_NAME, dim=embed.EMBED_DIM, repo_id="definitely-not/a-real-repo-xyz", filename="m.gguf")
    monkeypatch.setattr(embed, "_embedder", absent)
    with pytest.raises(SearchAssetMissingError) as err:
        embed.embed_query("x")
    assert err.value.details == {"asset": "embedding_model"}
