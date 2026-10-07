## 1. Tests first

- [x] 1.1 A long word-soup note does not bury a short answer (question mode), red on main
- [x] 1.2 Paging a question: each head row once, reranker called once, same order at any limit
- [x] 1.3 Lookups (one word, identifier, `order`, cold) keep their tiers and never rerank
- [x] 1.4 Update the scenarios this change rewrites

## 2. Build

- [x] 2.1 `SearchStore.lex_all`: chunks holding every term
- [x] 2.2 `fuzzy.candidates` takes extra ranked legs
- [x] 2.3 `Retrieval`: question head, blended ranking, head carried in the cursor
- [x] 2.4 `find` default `limit` 10; docstring; tool snapshot

## 3. Measure

- [x] 3.1 `make eval-retrieval`; record the delta in `docs/research/retrieval-eval-baseline.md`
- [x] 3.2 Real-vault eval (local) with the built code
- [x] 3.3 `make check` green

Notes: 1.1–1.3 live in `tests/services/search/test_find_question.py` (cold index, stub reranker).
The long-document slice for the committed eval stays open (a2kay-p0h0.10): the fictional corpus has
no word-soup documents, so it cannot show this change's gain.
