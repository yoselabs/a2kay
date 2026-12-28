from __future__ import annotations

from any_file import DEFAULT_SLUG_LENGTH as DEFAULT_MAX_LENGTH
from any_file import slugify


def word_slugify(text: str, *, max_length: int = DEFAULT_MAX_LENGTH, fallback: str = "untitled") -> str:
    whole = slugify(text, max_length=len(text) * 8 + 1, fallback=fallback)
    if len(whole) <= max_length:
        return whole
    if whole[max_length] == "-":
        return whole[:max_length]
    cut = whole.rfind("-", 0, max_length)
    return whole[:cut] if cut > 0 else whole[:max_length]


__all__ = ["DEFAULT_MAX_LENGTH", "slugify", "word_slugify"]
