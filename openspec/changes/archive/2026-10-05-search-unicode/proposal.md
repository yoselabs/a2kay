## Why

The retrieval research (`docs/research/retrieval-beyond-qmd.md`, gaps table) checked three
things in Russian text that the search spec already promises in spirit and the code breaks:

- An exact term's word boundary is ASCII (`[^a-z0-9]`): `Москва` matches inside `Москвач`,
  so a Cyrillic exact term is not `grep -w`, and a snippet can open on the wrong word.
- `ё` and `е` are two letters to the index: `елка` does not find `ёлка`. FTS5's
  `remove_diacritics` folds Latin only.
- Found while testing the fold: a query's terms were cut by a Python copy of the tokenizer
  (NFKD, every combining mark stripped). It turned `мой` into `мои` and `ёлка` into `елка`,
  terms the index never held, so any Russian word with `й` or `ё` missed itself.

## What Changes

- Whole-word matching (the exact-term post-filter and the snippet locator) treats letters
  and digits of every script as word characters; `_` stays a separator.
- The index folds `ё`→`е` (`Ё`→`Е`) before the tokenizer sees its text: the FTS5 table reads
  a view of the chunks with the body folded, and the insert/delete triggers fold the same
  way. A query's terms are folded the same way, and an exact term's regex accepts either
  letter.
- A query's terms come from FTS5's own tokenizer (the index's, without porter), not a
  Python copy of it.
- The built marker names the fold, so an index built before this is cold and rebuilds.
- No stemming change: a Russian stem column is later work (research E1); the view is where
  a second indexed column would be added.

## Capabilities

### Modified Capabilities
- `vault-search`: the keyword index folds `ё` to `е`; whole-word matching is Unicode-aware.

## Impact

`src/a2kay/services/search/match.py`, `index.py`, `query.py`. Every existing index rebuilds
once, on the cold path.
