---
id: 0060
title: find degrades through partial matches before meaning, and says what its filter left out
statement: find ranks entities holding most of a question's terms before meaning, names the kinds a where field left out, and echoes the call when total is 0.
concerns: [server]
status: accepted
decided_by: agent
updated: 2026-10-21
---

# 0060 — find degrades through partial matches before meaning, and says what its filter left out

## Context

The first filing job (a2kay-6x01.8) found two silent misses. A topical question no entity held
whole returned `total` 0 and `related` rows from the wrong project: the related tier ranks by
meaning, and an entity holding two of the three words was no better placed than one only close
in meaning. A date filter over several kinds dropped every kind with no `date` field, and the page
did not say so; an empty page read as "no data" with no way to see which part of the call excluded
everything.

## Decision

1. **A `partial` tier, between `text` and `related`.** When no entity holds every term of a
   question (no `name` or `text` row), the entities holding more than half of its terms come first,
   fewest missing first, then by score. Only a text of three terms or more has one: of two, "most"
   is both. Each row says `match: partial` and `missing`, the terms it lacks. Partial rows are not
   counted in `total`, which keeps meaning "the entities holding the words". They lead the head
   before the related rows and are recomputed, not carried, when a cursor resumes.
2. **`undeclared`.** For each `where` field the call needs held (all but `= null`), the kinds in
   scope that do not declare it and that have entities the rest of the call admits are named,
   field to kinds. A kind with no entities is not named: it left nothing out.
3. **`filter` on an empty page.** A page with `total` 0 carries how the call was read: the text,
   the kinds, the resolved `parent`/`backlinks_of`/`outgoing_of` refs, the `edge`, the `aspect`, and
   each `where` entry with a lifecycle class as its values, a date as the bound the comparison uses
   and a link as the entity it named.

4. **Readiness is said, never waited for** (a2kay-6x01.32). A text find on a search index not yet built is
   refused at once with `index_building` (the stage, how far it is, and that structured find works now); it
   starts the build if none runs and never holds the request for it. A text page carries `semantic: off`
   (no chunk embedded) or `partial` while the meaning leg is not whole, and nothing once it is.
5. **A miss says so and still lists what is nearest in meaning.** A page with `total` 0 lists its `related`
   rows, each marked `related`: a paraphrase shares no word with its answer, so meaning is its only
   evidence. `rows: compact` keeps `type`, `match`
   and `missing` on a text query. Question boilerplate ("decide", "choose") and Russian function words are
   dropped with the stopwords before terms are counted, so they are never `missing`.
6. **Silent empties are refused with the fix.** A `@class` on a free-text field that other kinds give that class,
   a time-like name (`date`) no kind declares, and a blank `text` are `invalid_filter` / `invalid_argument`
   naming the kind, the field and what to write.

7. **Weak related rows are flagged, never dropped** (a2kay-ba8o.60, a2kay-ba8o.63). A `related` row the main
   reranker rates under `Settings.related_floor` (0.01) is kept and carries `weak: true`; the page says how many
   (`weak`) and, with no reranker, `rerank: off`. A text match is never flagged.

8. **A question's text and related rows are one ranking; `total` is a facet, and page 1 shows a match when `total` counts
   one** (a2kay-e20a). The reranker orders text, partial and related rows together (find-ranking-redesign §4.4: first-row
   hits 20 to 26 of 40, MRR 0.60 to 0.71), so a counted row can rank behind related ones. When the first page of a text
   find (a `limit` of 2 or more, no name row) would hold none, the best counted row takes its last slot and nothing else
   moves; the cursor carries the head so a later page never repeats it. Measured on the retrieval eval at limits 5 and 10
   (short corpus, real models): the rule changed no page of 108 queries, so it cannot cost recall there; on the real
   vault it puts the one text match of a 40 km ride question into slot 5 of 5.

## Rejected

- Dropping related rows under a reranker floor (shipped 2026-11-12 in a2kay-ba8o.60, reversed the same day): on the
  real-model eval, 0.01 dropped 79 of 188 true rows, 38 of them answers, and 0.0005 still 14 answers. Flagged instead.
- Dropping a miss's meaning-only rows unless a word or the graph backs them, or below a reranker score:
  measured on the real-model retrieval eval (2026-10-21), it cut paraphrase nDCG@10 0.83 -> 0.56 and recency
  0.66 -> 0.54, and no score cutoff separates a nonsense query's rows (best 0.010-0.012) from real
  paraphrase answers (as low as 0.009).

- **Counted rows always ahead of related rows** (a2kay-e20a): reverts the one-ranking decision; on a 110-match question
  it would push the best meaning matches behind keyword matches.
- **Boosting partial matches inside the related ranking.** The reranker reorders the related pool
  by meaning and would put a partial match back behind a semantic one; a tier of its own says
  what the row is.
- **Counting partial rows in `total`.** `total` is the number of entities holding the words; an
  agent reads 0 as "none holds them", which stays true.
- **Echoing the filter on every page.** It costs every answer bytes and helps only when nothing
  matched; the tool list is at its byte budget, and so is the description that explains it.
- **Listing every kind without the field.** Without `type` that is most of the ontology; the
  kinds with entities are the ones the filter actually left out.

## History

- 2026-11-12: clause 7: a reranker floor flags weak related rows instead of dropping them (owner decision).
- 2026-10-21: clauses 4 to 6 added for a2kay-6x01.32 (review-find): the cold index, the semantic flag, the miss shape,
  compact text rows, question stopwords, the three silent empties.
- 2026-10-18: accepted by the agent implementing a2kay-6x01.8, for the owner to review.
