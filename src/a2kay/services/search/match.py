"""What a search query asks for: words, exact terms, and whether it is an identifier.

A query has two kinds of constraint. A **word** is matched the way the FTS index reads
prose — stemmed, case-folded (`rounds` finds `round`). An **exact term** is an
identifier token (`R189`, `2026-09`, `call/2026-08-01`) or a quoted phrase, and is
matched the way `grep -w -i` would: the literal text with a non-alphanumeric (or the
edge of the text) on each side. `R18` therefore does not find `R189`, and `2026-09`
finds `2026-09-14` but not `2026-07`.

A query made only of exact terms is **identifier-only**: it has a right answer, so it
gets no semantic tail and never loads the embedding model.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection

#: The FTS5 tokenizer: a run of letters and digits is one term, everything else
#: separates, diacritics fold (`café` is `cafe`), and porter stems prose (`rounds` finds
#: `round`). Digits are kept and porter leaves a term ending in one alone, so `r189`,
#: `rs1805009` and `2026` index whole.
FTS_TOKENIZE = "porter unicode61 remove_diacritics 2"

_PHRASE_RE = re.compile(r'"([^"]*)"')
#: One term as `FTS_TOKENIZE` cuts it: a run of letters and digits (`_` separates).
_TERM_RE = re.compile(r"[^\W_]+")
#: Separators that, inside a token, make it an identifier (`call/2026-08-01`, `a_b`, `e.g`).
_ID_INNER = frozenset("/-_.:")
#: Punctuation a token may carry at its edges without it being part of the token.
_EDGE_PUNCT = "\"'`.,;:!?()[]{}<>"


@dataclass(frozen=True)
class ParsedQuery:
    words: tuple[str, ...]
    exact: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not self.words and not self.exact

    @property
    def is_identifier(self) -> bool:
        """Every constraint is exact: no fuzzy tier, no embedding."""
        return not self.words and bool(self.exact)


def is_identifier_token(token: str) -> bool:
    """A token with a digit, or with a `/ - _ . :` between two other characters."""
    if any(ch.isdigit() for ch in token):
        return True
    return any(ch in _ID_INNER for ch in token[1:-1])


def parse(query: str) -> ParsedQuery:
    """Split ``query`` into words and exact terms, in the order they were written."""
    exact: list[str] = []
    words: list[str] = []
    rest = query
    if query.count('"') >= 2:
        exact.extend(p.strip() for p in _PHRASE_RE.findall(query) if p.strip())
        rest = _PHRASE_RE.sub(" ", query)
    for raw in rest.split():
        token = raw.strip(_EDGE_PUNCT)
        if not any(ch.isalnum() for ch in token):
            continue
        (exact if is_identifier_token(token) else words).append(token)
    return ParsedQuery(words=tuple(words), exact=tuple(exact))


def boundary_pattern(term: str) -> str:
    """A case-insensitive regex for ``term`` as a whole word (RE2 and Python `re` alike).

    Whitespace inside a phrase matches any run of whitespace, so a phrase broken across
    lines still matches.
    """
    body = r"\s+".join(re.escape(part) for part in term.split())
    return rf"(?i)(^|[^a-z0-9]){body}($|[^a-z0-9])"


def _fold(text: str) -> str:
    """Lowercased, diacritics removed — what `remove_diacritics 2` does to a term."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))


def fts_terms(text: str, stopwords: Collection[str]) -> list[str]:
    """The terms the FTS index would make of ``text`` (before stemming), stopwords dropped.

    The index keeps stopwords; a query drops them, so `notes about the budget` asks for
    `notes` and `budget` only, as it did when the index left them out.
    """
    return [t for t in _TERM_RE.findall(_fold(text)) if t not in stopwords]


__all__ = ["FTS_TOKENIZE", "ParsedQuery", "boundary_pattern", "fts_terms", "is_identifier_token", "parse"]
