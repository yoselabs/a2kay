"""a2kay's search-query policy over the shelf's ``fts-query``: the ё fold and the index config.

``fts_query`` splits a query into words and exact terms, builds the `grep -w` regexes and
cuts a query with the FTS5 tokenizer itself. a2kay decides what the index folds: `ёлка`
is `елка`, on the index side (:func:`fold_sql`) and the query side alike, because Russian
prints `ёлка` as `елка` more often than not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import fts_query
from fts_query import Fold, Tokens, parse

if TYPE_CHECKING:
    from collections.abc import Collection

#: The FTS5 tokenizer: porter-stemmed unicode61, diacritics folded (see ``fts_query``).
FTS_TOKENIZE = fts_query.DEFAULT_TOKENIZE

#: Letters folded before the tokenizer sees a text, on the index side and the query side
#: alike. A change here changes what the index holds: it must change :data:`FTS_CONFIG`
#: too, so an index built before it is cold.
YO = Fold({"\u0451": "\u0435", "\u0401": "\u0415"})  # small and capital yo to ie

#: What the keyword index is built with: the fold, then the tokenizer. The built marker
#: names it, so an index built under another configuration is cold (sqlite-search D4).
FTS_CONFIG = f"fold-yo {FTS_TOKENIZE}"


def boundary_pattern(term: str) -> str:
    """``term`` as a whole word in any script, `ёлка` and `елка` matching each other."""
    return fts_query.boundary_pattern(term, YO)


def word_start(prefix: str) -> str:
    """A word that begins with ``prefix``, in any script, `ёлка` and `елка` matching each other."""
    return fts_query.word_start(prefix, YO)


def fold_sql(expr: str) -> str:
    """The SQL that folds the SQL expression ``expr`` as the index holds it."""
    return YO.sql(expr)


def fts_terms(text: str, stopwords: Collection[str]) -> list[str]:
    """The terms the index would make of ``text`` (before stemming), stopwords dropped."""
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
