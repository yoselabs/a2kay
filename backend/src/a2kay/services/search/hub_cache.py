"""Where the Hugging Face hub cache is: the one place the pull (``model_cache``) and the loaders (``rerank``) agree on."""

from __future__ import annotations

import os
from pathlib import Path


def hub_cache_dir() -> Path:
    """The Hugging Face hub cache this process's loaders read: ``HF_HUB_CACHE``, else ``HF_HOME/hub``."""
    explicit = os.environ.get("HF_HUB_CACHE")
    if explicit:
        return Path(explicit)
    home = os.environ.get("HF_HOME")
    return (Path(home) if home else Path.home() / ".cache" / "huggingface") / "hub"
