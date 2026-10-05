## Context

On main, `find(text=…)` ranks in three tiers: `name` (the graph's `node_key`), `text` (every word
and exact term in the entity, RRF of BM25 and cosine over that set) and `related` (OR-BM25 and
cosine over chunks, RRF), the last offered only when the first two are empty. The embedder is
`bge-small-en-v1.5` (English only); there is no reranker, no graph signal and one phrasing per
call. The research note `docs/research/retrieval-beyond-qmd.md` proposed a separate `recall` tool;
Alex decided instead (2026-10-05) to grow `find`: `text` takes a list of phrasings, rows carry
passages and linked entities, the exact tiers and `total` stay as they are, the `related` tier
gets the new pipeline, English is the headline metric, extra latency is accepted.

The spike `spike/retrieval-ladder` ran each candidate stage on `make eval-retrieval`
(`tests/retrieval_eval/`: 378 fictional entities, 108 graded queries in ten categories, 93
English and 15 Russian). The runner gained `--lang`, a by-language table and an English-only
per-category table, `--phrasings`, `--set` (the tier's knobs) and `--embedder`.

## Goals / Non-Goals

**Goals:**
- English nDCG@10 up, every category held (no category down by more than one point).
- `name`, `text` and `total` unchanged in membership; exact-only texts never load a model.
- Russian and cross-lingual queries not worse.

**Non-Goals:**
- A new tool, a server-side generative model, query rewriting on the server.
- Recency ("latest X") and date-aware ranking — the eval's weakest category, a planner's job.
- Russian stemming, learned sparse retrieval, the corrective widening pass, `coverage`.

## The ladder

Gate: keep a step only if English nDCG@10 rises by two points and no English category drops by
more than one. Each step is measured on the stack kept so far. "EN" is every English query (93,
including 12 English questions whose answers are Russian notes); "EN mono" leaves those 12 out;
latency is the wall time of the `find` call, warm, M3 Max (models on MPS; the shipped embedder
runs on CPU through `anyembed`, see Risks).

| step | what | EN nDCG@10 | EN mono | overall | RU | multihop | crosslingual | p50 / p95 ms | kept |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| E0 | main | 0.591 | 0.660 | 0.580 | 0.515 | 0.277 | 0.134 | 18 / 21 | baseline |
| E0b | related tier fills the page after name/text | 0.601 | 0.671 | 0.593 | 0.542 | 0.277 | 0.134 | 17 / 20 | yes, structural (+1.0; can only append rows) |
| E1 | chunk context header in the embedding (bge-small) | 0.598 | 0.668 | 0.588 | 0.528 | 0.277 | 0.142 | 16 / 19 | no (−0.3; paraphrase −4.0) |
| E2 | reranker bge-reranker-v2-m3, pure order, top 30 × 2 passages | 0.683 | 0.756 | 0.672 | 0.605 | 0.312 | 0.210 | 1153 / 1741 | **yes** (+8.2) |
| E2' | reranker Qwen3-Reranker-0.6B (seq-cls) | 0.679 | 0.751 | 0.669 | 0.605 | 0.302 | 0.213 | 3102 / 6193 | no (same quality, 3× slower) |
| E2'' | bge reranker, qmd position-aware blend | 0.609 | 0.675 | 0.601 | 0.554 | 0.277 | 0.166 | 634 / 853 | no (the blend keeps the fused order) |
| E2''' | E2 + context header | 0.693 | 0.758 | 0.679 | 0.590 | 0.304 | 0.236 | 690 / 945 | no (+1.0; keyword −2.7) |
| E3a | graph leg fused, no boost | 0.689 | 0.763 | 0.679 | 0.617 | 0.378 | 0.219 | 582 / 783 | no (+0.6; the reranker demotes it) |
| E3b | graph leg + boost decaying down the graph's order | 0.732 | 0.812 | 0.716 | 0.617 | 0.892 | 0.219 | 577 / 757 | no (recency −1.7) |
| E3 | graph leg + flat boost (0.5) of its answers | 0.728 | 0.808 | 0.713 | 0.617 | 0.840 | 0.219 | 577 / 803 | **yes** (+4.5) |
| E4a | embedder bge-base-en-v1.5 | 0.731 | 0.801 | 0.714 | 0.605 | 0.839 | 0.248 | 593 / 840 | no (paraphrase −4.7) |
| E4 | embedder **bge-m3** | 0.854 | 0.840 | 0.868 | 0.960 | 0.839 | 0.945 | 495 / 743 | **yes** (+12.6; EN mono +3.2) |
| E4b | embedder Qwen3-Embedding-0.6B | 0.833 | 0.826 | 0.850 | 0.951 | 0.843 | 0.895 | 506 / 838 | no (paraphrase −5.5) |
| E4c | embedder granite-embedding-311m-multilingual-r2 | 0.860 | 0.846 | 0.872 | 0.944 | 0.848 | 0.937 | 529 / 969 | no (keyword −2.2, paraphrase −2.2) |
| E4' | E4 + context header | 0.868 | 0.855 | 0.881 | 0.960 | 0.838 | 0.949 | 488 / 627 | no (+1.4, under the bar; recency +12.8) — **open decision** |
| E5 | caller phrasings (2 per paraphrase / fuzzy query) | 0.858 | 0.844 | 0.872 | 0.960 | 0.839 | 0.945 | 459 / 678 | ships as Alex's API (+0.4; paraphrase +2.3) |
| E5' | E5 + a translation for every cross-lingual query | 0.858 | 0.844 | 0.872 | 0.960 | 0.839 | 0.945 | 548 / 954 | no gain (bge-m3 already crosses) |

Per English category, main → kept stack (E4): exact_id 0.874 → 0.890, exact_phrase 0.845 →
0.845, keyword 0.806 → 0.867, paraphrase 0.543 → 0.843, crosslingual 0.127 → 0.950, name_script
0.839 → 0.954, fuzzy_decision 0.638 → 0.810, multihop 0.277 → 0.839, recency 0.211 → 0.506,
decoy 0.905 → 0.986. Russian: crosslingual 0.144 → 0.937, name_script 0.674 → 0.946, keyword
0.979 → 1.000, exact_phrase 1.000 → 1.000, recency 0.741 → 0.995.

As shipped (bge-m3 through `anyembed` on CPU, reranker on MPS, passages and neighbours on the
rows) the full eval reproduces E4 exactly — EN 0.854, overall 0.869, RU 0.960 — at 714 / 978 ms
p50 / p95; with the eval's phrasings, EN 0.858. The ladder rows embed on MPS, hence lower latency.

What the rerank does to candidates: with the reranker off, bge-m3 reaches English Recall@20 0.859
(bge-small 0.716) and nDCG@10 0.672; the reranker turns the same candidates into 0.854. The
embedder decides what is found, the reranker what comes first.

## Decisions

**D1. The related tier fills the page (E0b).** On main one lexical hit shut out every semantic
answer (`k04 connection pool` returned one of three answers). Filling after the exact rows can
only append rows, so no query loses; `total` still counts `name` and `text` only. Not after the
matches of a one-word text — a lookup ("Fabrikam", `tests/coldvault` q17) whose answer is exactly
what says the word; no eval query moved. Never for an
exact-only text, never with `order`.

**D2. `text` is a string or a list; the first phrasing is the question.** It alone decides
`name`, `text` and `total`, so the exact contract does not depend on how many rewrites a caller
sends. Every phrasing adds a BM25 leg and a cosine leg to the related fusion (first ×2, others
×1, qmd's weighting); the reranker reads the first. Blank and repeated phrasings are dropped; the
cursor is bound to the list. Measured gain is small (+0.4 EN, +2.3 paraphrase) because bge-m3 and
the reranker already absorb paraphrase; the list is what lets a caller translate or decompose
without a second call.

**D3. Reranker `bge-reranker-v2-m3`, pure order, top 30 entities × 2 passages.** Apache-2.0,
EN + RU, a plain cross-encoder (`AutoModelForSequenceClassification`). Qwen3-Reranker-0.6B
matched it at 3× the latency. The qmd blend (0.75/0.60/0.40 by rank) kept the fused order and
lost most of the gain. Input is the chunk under its context header (kind · title · parent title ·
heading path) — the header is read by the reranker even though the embedder does not use it.
On by default (D9 of the research); `SETTINGS.rerank = None` turns it off.

**D4. Graph leg with a flat boost of its answers.** Linking: every 1-3 word span of the
question that is exactly a name (`nodes_named`), and every capitalised word of ≥3 letters that
opens a title (`Robin` → *Robin Vale*), possessive `'s` dropped. Spread: two steps of
personalized PageRank (α 0.5) from the seeds over every edge both ways, body mentions weighted
0.5. The first kind the question names ("decisions in projects Robin owns" → decision) marks the
reached entities of that kind as answers. The leg is fused as one RRF leg (weight 1) and its
answers gain 0.5 after the rerank — all alike: a boost decaying down the graph's order won
multihop by 5 more points and cost recency 1.7 (gate). Known limit: stakeholder roles do not
survive into edges (`stakeholders` become `mention`s), so a reviewer's projects are reached like
an owner's — m01 keeps two decoys in its top five.

**D5. Embedder `bge-m3`.** The only candidate that passed the gate: +12.6 EN, +3.2 EN mono,
Russian +44.5. MIT; CLS pooling, so `anyembed.LocalEmbedder` runs it unchanged (1024-d, no query
instruction). granite-r2 scored a little higher overall but lost keyword and paraphrase; Qwen3
lost paraphrase and needs last-token pooling `anyembed` lacks.

**D6. Context header in the embedding stays off (open).** Computed and stored per chunk
(`title`, `parent`, `heading`, `section` columns) and read by the reranker; embedding it is one
flag (`SETTINGS.ctx_prefix`). On bge-m3 it gave +1.4 EN, recency +12.8, fuzzy_decision +2.8, no
category down — under the +2 bar. Free at query time; costs one re-embed. Alex's call.

**D7. Rows carry `passages` and `related`; `snippet` goes.** A text-query row carries up to two
passages `{section, text}` (the best chunks: the text tier's by BM25, the related tier's in
reranker order; a section id is the one `read(ref, section)` opens — a heading slug deduped as
`read` dedupes it, or `lines:A-B` outside any heading; none for a frontmatter statement) and up
to three linked entities `{ref, title, type, edge}` — those also in the results first, then
declared links and containment, then body mentions. `snippet` was the first passage's text and
is dropped from `find` rows (the spoke `search` keeps it). The `dir` of an edge is not shown
(Alex's shape): `contained_in` reads both ways.

**D8. Where the work runs.** The reranker runs inside `Retrieval.page`, on the event loop, as
the BM25 and cosine legs already do (sub-millisecond each). At ~0.3-1.8 s per call that blocks
other verbs. Not solved in the spike — see Risks.

## Wire bytes (E6)

Measured as an agent receives them (in-memory `fastmcp.Client`, compact JSON, as
`tests/contracts/test_mcp_tool_list.py` does):

- Tool list: 7,935 B → 7,978 B (+43 B, the `text` list schema); budget 12,288 B.
- A text-query `find` page (limit 20) over the 108 eval queries: mean 5,133 B → 8,316 B (+62 %),
  median 5,788 → 9,452 B, max 8,483 → 13,584 B. The growth is the second passage and the three
  neighbours per row. Trimming candidates: one passage for related rows past the tenth, no
  passage that only repeats the title heading.

## Risks / Trade-offs

- [Event-loop blocking] → run the text branch of `page` in a worker thread (`to_thread_joined`;
  the search and graph connections are `check_same_thread=False`), or split candidate gathering
  from the rerank so only the model call leaves the loop. Must land before `serve` uses it.
- [CPU-only hosts] → bge-m3 on CPU embeds ~17 chunks/s (a 40k-chunk vault ≈ 40 min in the warm
  service) and 67 ms per query; the reranker on CPU is seconds per call. `anyembed` should gain a
  `device` (MPS/CUDA when present); `SETTINGS.rerank = None` is the escape hatch.
- [RAM] → bge-m3 ~2.2 GB fp32 on CPU (~1.1 GB fp16), the reranker ~1.1 GB fp16 on MPS; against
  ~130 MB for bge-small. Disk: ~2.2 GB each in the image.
- [Tests load bge-m3] → the `model`-marked tests embed with the real model; the suite's first
  model load grows from ~1 s to ~20 s. The reranker never loads in the suite (`tests/conftest.py`
  stubs `rerank.score`).
- [Eval is small] → 93 English queries; one query moves a category of eight by ~1.2 points.
  The gate is coarse; the large steps (E2, E3, E4) are far beyond noise, the small ones are not.
- [Graph leg false positives] → a capitalised common word that opens a title seeds the walk; the
  boost applies only when a kind is also named, which bounds the damage (decoy held at 0.986).

## Migration Plan

`SCHEMA_VERSION` 3 and the model in the built marker: every index is cold once and rebuilds and
re-embeds in the warm service. `scripts/prefetch_assets.py` bakes bge-m3 and the reranker.

## Open Questions

- D6: embed the context header (+1.4 EN, recency +12.8)?
- D7: show `dir` on `related` entries (`contained_in` is ambiguous without it)?
- Promote the reranker seam to the shelf as `anyrerank` now, or on a second consumer?
