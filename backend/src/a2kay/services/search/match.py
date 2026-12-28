from __future__ import annotations

from typing import TYPE_CHECKING

import fts_query
from fts_query import Fold, Tokens, parse

if TYPE_CHECKING:
    from collections.abc import Collection

FTS_TOKENIZE = fts_query.DEFAULT_TOKENIZE

YO = Fold({"\u0451": "\u0435", "\u0401": "\u0415"})

FTS_CONFIG = f"fold-yo {FTS_TOKENIZE}"


def boundary_pattern(term: str) -> str:
    return fts_query.boundary_pattern(term, YO)


def word_start(prefix: str) -> str:
    return fts_query.word_start(prefix, YO)


def fold_sql(expr: str) -> str:
    return YO.sql(expr)


def fts_terms(text: str, stopwords: Collection[str]) -> list[str]:
    return fts_query.fts_terms(text, stopwords, fold=YO, tokenize=FTS_TOKENIZE)


__all__ = [
    "FTS_CONFIG",
    "FTS_TOKENIZE",
    "YO",
    "Tokens",
    "boundary_pattern",
    "fold_sql",
    "fts_terms",
    "parse",
    "word_start",
]
