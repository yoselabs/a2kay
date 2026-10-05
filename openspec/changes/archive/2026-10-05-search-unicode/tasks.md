## 1. Unicode word boundaries

- [x] 1.1 Tests: `Москва` does not match `Москвач` or `Москве`; Greek and accented Latin words match whole; `_` still separates; ASCII id/date cases unchanged.
- [x] 1.2 `boundary_pattern` and the snippet's word locator use a letter-or-digit class of any script.

## 2. `ё` folds to `е`

- [x] 2.1 Tests: `ёлка`, `елка`, `ЁЛКА` find the same entities as a word and inside an exact phrase; an update and a removal of `ё` text keep the FTS integrity check green; an index built before the fold is cold.
- [x] 2.2 The FTS table reads a folded view of the chunks; the triggers fold; the built marker names the fold.
- [x] 2.3 A query's terms are cut by FTS5's own tokenizer over folded text (fixes `й` and `ё` in Russian words).
