## Why

`find(text=…)` put every entity holding all the query's words — anywhere, across its chunks — ahead
of every entity only close in meaning. On the real vault long documents (source lists, analyses,
registers) hold almost every common word, so a reworded question's answer sat below them or off the
page (a2kay-t053). A 40-question eval on a copy of the real vault: the answer was the first row for
20 questions today and for 26 with one ranking of both kinds, reranked; paraphrased facts deep in a
body went from MRR 0.48 to 0.74. No system surveyed (qmd, GBrain, Elasticsearch, Vespa, Azure,
Weaviate, Basic Memory) ranks whole-document all-words matches ahead of semantic ones
(`docs/research/find-ranking-redesign.md`).

## What Changes

- A **question** (any text but an identifier-only text, a one-word text with matches, a text with
  `order`, or a text before anything is embedded) is ranked once: `name` rows first, then a head of
  30 entities — `text` and `related` together — fused from the keyword, dense, all-words-in-one-chunk,
  text-tier and graph legs and ordered by the reranker, then the `text` rows the head left out.
- `match` stays a label (`name` / `text` / `related`); `total` still counts `name` and `text`
  exactly.
- The head is ranked on the first page and carried in the cursor; later pages do not rerank.
- **Lookups** (identifiers, one word, `order`, cold index) keep today's tiers.
- `find`'s default `limit` goes from 20 to 10: after the change the answer is in the top 10 for 33 of
  40 questions and in the top 20 for 35.

## Impact

- Spec: vault-search "Agent-facing hybrid search verb", "The related tier is reranked".
- Code: `src/a2kay/services/retrieval.py`, `src/a2kay/services/search/fuzzy.py`,
  `src/a2kay/services/search/index.py`, `src/a2kay/routers/graph.py` (default `limit`, docstring).
- Eval: `tests/retrieval_eval` gains a long-document case; baseline re-recorded.
- The spoke and CLI `search` keep their tiers.
