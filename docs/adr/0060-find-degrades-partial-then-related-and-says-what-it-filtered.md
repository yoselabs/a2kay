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
5. **A miss lists no row only the meaning leg found.** On a page with `total` 0, a `related` row stays only
   when a keyword or the graph leg backs it (it holds a word of a wording, or the graph ties it to the
   question); the nearest neighbours of a nonsense word are not listed. A row whose best passage is in another
   script than the question (Russian asked of an English decision) stays: it can share no word, so only
   meaning can back it (a2kay-6x01.36). `rows: compact` keeps `type`, `match`
   and `missing` on a text query. Question boilerplate ("decide", "choose") and Russian function words are
   dropped with the stopwords before terms are counted, so they are never `missing`.
6. **Silent empties are refused with the fix.** A `@class` on a free-text field that other kinds give that class,
   a time-like name (`date`) no kind declares, and a blank `text` are `invalid_filter` / `invalid_argument`
   naming the kind, the field and what to write.

7. **The reranker is off by default** (a2kay-6x01.34): `fuzzy.Settings.rerank` is `None`. On CPU it cost 20-70 s a
   text find and ordered paraphrases worse than the fused order (review-find-real). `python -m evals.retrieval
   --rerank` measures it on; the baseline is one kind of run and the other prints "not comparable".

## Rejected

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

- 2026-10-21: clauses 4 to 6 added for a2kay-6x01.32 (review-find): the cold index, the semantic flag, the miss shape,
  compact text rows, question stopwords, the three silent empties.
- 2026-10-18: accepted by the agent implementing a2kay-6x01.8, for the owner to review.
