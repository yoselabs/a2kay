"""What a search query asks for: words, exact terms, and whether it is an identifier.

A query has two kinds of constraint. A **word** is matched the way the FTS index reads
prose — stemmed, case-folded (`rounds` finds `round`). An **exact term** is an
identifier token (`R189`, `2026-09`, `call/2026-08-01`) or a quoted phrase, and is
matched the way `grep -w -i` would: the literal text with a non-alphanumeric (or the
edge of the text) on each side. `R18` therefore does not find `R189`, and `2026-09`
finds `2026-09-14` but not `2026-07`. Letters and digits of every script count, so
`Москва` does not find `Москвач`.

Both sides read `ёлка` as `елка` (and `Ёж` as `Еж`): the index folds its text before the
tokenizer sees it, a query's terms are folded the same way, and an exact term's regex
accepts either letter.

A query made only of exact terms is **identifier-only**: it has a right answer, so it
gets no semantic tail and never loads the embedding model.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

#: The FTS5 tokenizer: a run of letters and digits is one term, everything else
#: separates, diacritics fold (`café` is `cafe`), and porter stems prose (`rounds` finds
#: `round`). Digits are kept and porter leaves a term ending in one alone, so `r189`,
#: `rs1805009` and `2026` index whole.
FTS_TOKENIZE = "porter unicode61 remove_diacritics 2"

#: Letters folded before the tokenizer sees a text, on the index side and the query side
#: alike. `remove_diacritics` folds Latin only, so `ёлка` and `елка` would be two terms;
#: Russian prints `ёлка` as `елка` more often than not. A change here changes what the index
#: holds: it must change :data:`FTS_CONFIG` too, so an index built before it is cold.
_FOLD = {"\u0451": "\u0435", "\u0401": "\u0415"}  # small and capital yo to ie
_FOLD_TABLE = str.maketrans(_FOLD)

#: What the keyword index is built with: the fold, then the tokenizer. The built marker
#: names it, so an index built under another configuration is cold (sqlite-search D4).
FTS_CONFIG = f"fold-yo {FTS_TOKENIZE}"

#: An exact term's spelling of each folded letter: either one, case aside.
_FOLD_CLASS: dict[str, str] = dict.fromkeys("\u0435\u0451\u0415\u0401", "[\u0435\u0451]")
#: A letter or digit of any script; `_` is a separator, as it is to the tokenizer.
_WORD_CHAR = r"[^\W_]"

_PHRASE_RE = re.compile(r'"([^"]*)"')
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
    """A case-insensitive Python regex for ``term`` as a whole word, in any script.

    No letter or digit (of any script) may touch either end. Whitespace inside a phrase
    matches any run of whitespace, so a phrase broken across lines still matches;
    `ёлка` and `елка` match each other, as they do in the index.
    """
    body = r"\s+".join(_literal(part) for part in term.split())
    return rf"(?i)(?<!{_WORD_CHAR}){body}(?!{_WORD_CHAR})"


def word_start(prefix: str) -> str:
    """A case-insensitive Python regex for a word that begins with ``prefix``, in any script."""
    return rf"(?i)(?<!{_WORD_CHAR}){_literal(prefix)}"


def _literal(text: str) -> str:
    """``text`` escaped for a regex, each folded letter matching either spelling."""
    return "".join(_FOLD_CLASS.get(ch) or re.escape(ch) for ch in text)


def fold(text: str) -> str:
    """``text`` with the letters :data:`FTS_CONFIG` folds replaced, as the index holds it."""
    return text.translate(_FOLD_TABLE)


def fold_sql(expr: str) -> str:
    """The SQL for :func:`fold` over the SQL expression ``expr`` — the index side's fold."""
    for src, dst in _FOLD.items():
        expr = f"replace({expr}, '{src}', '{dst}')"
    return expr


class Tokens:
    """FTS5's own tokenizer, run over a few texts: the terms the index files each under.

    A private in-memory database, so it never touches an index file or its locks, and
    a query's terms are cut, case-folded and stripped of diacritics exactly as the
    index's are — no Python copy of the tokenizer to drift from it (sqlite-search D6).
    """

    def __init__(self, tokenize: str) -> None:
        self._conn = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        self._conn.execute(f"CREATE VIRTUAL TABLE tok USING fts5(body, tokenize='{tokenize}')")
        self._conn.execute("CREATE VIRTUAL TABLE tok_vocab USING fts5vocab(tok, instance)")
        self._lock = threading.Lock()

    def cut(self, texts: Sequence[str]) -> list[list[str]]:
        """Each text's terms, in order. The texts go in as written: fold them first."""
        out: list[list[str]] = [[] for _ in texts]
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.executemany("INSERT INTO tok(rowid, body) VALUES (?, ?)", list(enumerate(texts)))
                rows = self._conn.execute("SELECT doc, term FROM tok_vocab ORDER BY doc, offset").fetchall()
            finally:
                self._conn.execute("ROLLBACK")
        for doc, term in rows:
            out[doc].append(term)
        return out

    def close(self) -> None:
        self._conn.close()


@cache
def _unstemmed() -> Tokens:
    """The index tokenizer without porter: terms as written, folded."""
    return Tokens(FTS_TOKENIZE.removeprefix("porter "))


def fts_terms(text: str, stopwords: Collection[str]) -> list[str]:
    """The terms the FTS index would make of ``text`` (before stemming), stopwords dropped.

    The index keeps stopwords; a query drops them, so `notes about the budget` asks for
    `notes` and `budget` only, as it did when the index left them out.
    """
    return [t for t in _unstemmed().cut([fold(text)])[0] if t not in stopwords]


__all__ = [
    "FTS_CONFIG",
    "FTS_TOKENIZE",
    "ParsedQuery",
    "Tokens",
    "boundary_pattern",
    "fold",
    "fold_sql",
    "fts_terms",
    "is_identifier_token",
    "parse",
    "word_start",
]
