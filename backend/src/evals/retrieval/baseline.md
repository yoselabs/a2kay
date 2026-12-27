# Retrieval eval — baseline with find-fuzzy-tier (2026-10-06)

The ranking-quality baseline of `find(text=...)` as find-fuzzy-tier ships it: the related tier
fills the page, bge-m3 (GGUF Q8_0 on llama.cpp, Metal) embeds each chunk under its context
header, a graph leg, and the bge-reranker-v2-m3 cross-encoder (MPS) on by default. Every later
retrieval change re-runs `just eval retrieval` and reports its delta against the tables below. A
change to the corpus or the judgments re-records this file. The previous baseline (main before
the change, bge-small-en-v1.5, no reranker) is in git history (`20c15af`, re-recorded `b24c9cf`).

- **What runs.** `src/evals/retrieval/`: a seeded, fictional, bilingual vault — 98
  hand-written anchors and 280 filler entities; 108 queries in ten categories, each judged 0-3
  per entity (`queries.yml`). Each query is one call of the `find` verb in-process
  (`GraphRouter.query(text=..., limit=20)`), one text per call (no extra phrasings).
- **Code measured.** Branch `impl/find-fuzzy-tier` at `a32ffd0`.
- **Mode.** Warm: the index is built and every chunk embedded first.
- **Metrics.** nDCG@10 with gain `2^g - 1`; Recall@20 and MRR over the answer set
  (grade >= 2). Latency is the wall time of the verb call, per query, warm, M3 Max.
- **How it was run.** Serially, one process, no other a2kay run alongside; the machine was not
  idle: the 1-minute load average was 5.9 at the start and 11.9 at the end (other apps and
  another agent's process). Quality numbers are deterministic; latency is not — an earlier run
  of the same code at load ~10 gave p50 447 / p95 582 ms.
- **Full data.** `baseline.json` beside this file.

## Re-recorded at the two-stage rerank (2026-10-23, a2kay-n0jy)

`baseline.json` and the report at the end of this file now hold the short corpus as `8255a43`
ranks it (before: `d18435c`, 2026-10-08, the torch reranker on the Mac). The corpus, the 108 query ids and
the judgments are the same (three query texts were reworded, below); what moved is
the ranking, by accepted changes only: the reranker as ONNX int8 at 512 tokens (`d93b33a`), then
the two-stage cascade of ADR 0069 (`fc5565c`, bge at 256 tokens from `1cd39f7`), with the lean
first intro (ADR 0068) and the miss behaviour (ADR 0060: question words dropped before terms are
counted) on the way. ADR 0069 already states the cost: nDCG@10 0.856 to 0.858 at the cascade,
against 0.874 for the single stage.

Devbox (Ryzen 9 9950X3D, 4 onnxruntime threads), real models, warm, `uv run python -m
evals.retrieval`. Load average 1.29 at start, 6.89 at end; other jobs ran on the box meanwhile
(it was 14 a few minutes after), so the latencies are not comparable with the old ones or with each
other: compare quality only. Quality is deterministic.

The path in three steps, nDCG@10 by category (the middle column is a run of `fc5565c^`, the
single-stage int8 reranker at 512 tokens, the commit before the cascade, on the same queries):

| category | n | recorded 2026-10-08 (torch) | single stage int8 | now, two stages | change |
|---|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.890 | 0.890 | 0.000 |
| exact_phrase | 10 | 0.876 | 0.876 | 0.876 | 0.000 |
| keyword | 12 | 0.892 | 0.893 | 0.886 | -0.006 |
| paraphrase | 14 | 0.849 | 0.841 | 0.782 | **-0.067** |
| crosslingual | 19 | 0.946 | 0.934 | 0.936 | -0.011 |
| name_script | 6 | 0.978 | 0.982 | 0.974 | -0.004 |
| fuzzy_decision | 11 | 0.836 | 0.823 | 0.818 | -0.018 |
| multihop | 8 | 0.839 | 0.836 | 0.830 | -0.009 |
| recency | 8 | 0.658 | 0.646 | 0.563 | **-0.096** |
| decoy | 10 | 0.981 | 0.975 | 0.967 | -0.014 |
| **overall** | 108 | 0.881 | 0.874 | 0.858 | -0.022 |
| Recall@20 | 108 | 0.952 | 0.950 | 0.951 | -0.001 |
| MRR | 108 | 0.915 | 0.915 | 0.903 | -0.012 |

Where the points went:

- **Torch to ONNX int8 at 512 tokens: -0.007**, spread thin (no category over 0.012), the quantised
  graph and 512-token cut against torch fp32, plus the `x04` rewording below. Accepted: ADR 0069 and
  the rerank research notes.
- **Single stage to the cascade: -0.016**, nearly all in paraphrase and recency, as the research
  note's round 4 says in advance ("the single stage is still better ... mostly recency, paraphrase
  and multihop"). Recency: `r05` "most recent interview" 0.54 to 0.08 (-0.46 on one query, -0.058
  of the category) and `r07`, `r01` -0.15, -0.08. Paraphrase: `x04` "guide for people joining the
  org" 0.79 to 0.10 (-0.69 on one query, -0.049 of the category), `x09` -0.20. Eight to 14 queries
  per category: one query is the whole move.
- Offsetting gains: `f08` +0.35, `c07` +0.18, `x13` +0.10.
- Nothing else moved a category by more than 0.02. No category fell without an accepted cause.
- `x04` also carries a wording change: the query read "joining the company" when the old baseline
  was recorded and reads "joining the org" now (the vault's `org` kind; "claims" became
  "assessments" in `m02`, `m08` likewise). That alone is -0.21 on `x04` (1.0 to 0.79) and shows in
  the single-stage column.

## The long corpus (2026-10-23, a2kay-6x01.42)

`uv run python -m evals.retrieval --corpus long` runs the same entities and the same 108 judged
queries over bodies as long as real notes (`longform.py`): chunks of 600 to 1100 characters, bge
pairs of a median 257 tokens (p90 373, max 514; half over 256), about 31% Cyrillic, with tables and
lists, the answering text at a random place in the body. Its baseline is `baseline-long.json`
(a run is compared with its own corpus's), recorded on `7e5d7e2` with bge at 256 tokens, the value
this change ships. Devbox (Ryzen 9 9950X3D, 4 onnxruntime threads), warm, load average 2.7 at
start, 5.5 at end (the run's own threads); one run at a time.

| slice | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|
| long, overall (108) | 0.8095 | 0.9235 | 0.8492 | 1959 | 2110 |
| short, overall (108, the table below) | 0.858 | 0.951 | 0.903 | 626 | 1014 |

The long corpus is harder (a buried answer in a diluted chunk) and its finds are three times
slower: the short corpus' passages hid both. The rerank rounds are in
`docs/research/2026-10-rerank-latency.md`, round 5.

## Before and after

| slice | main (bge-small, no reranker) | shipped |
|---|---:|---:|
| EN nDCG@10 (93 queries) | 0.591 | **0.867** |
| EN mono (81; leaves out English questions answered by Russian notes) | 0.660 | **0.854** |
| overall (108) | 0.581 | **0.880** |
| RU (15) | 0.515 | **0.960** |
| p50 / p95 ms, text queries | 18 / 21 | 554 / 762 |
| p50 ms, exact-only (ids, quoted phrases) | ~2 | ~2 |

English queries by category, nDCG@10:

| category | n | main | shipped |
|---|---:|---:|---:|
| exact_id | 10 | 0.874 | 0.890 |
| exact_phrase | 8 | 0.845 | 0.845 |
| keyword | 10 | 0.806 | 0.871 |
| paraphrase | 14 | 0.543 | 0.841 |
| crosslingual | 12 | 0.127 | 0.955 |
| name_script | 3 | 0.839 | 0.954 |
| fuzzy_decision | 11 | 0.638 | 0.838 |
| multihop | 8 | 0.277 | 0.838 |
| recency | 7 | 0.211 | 0.634 |
| decoy | 10 | 0.905 | 0.986 |

- With the eval's alternative phrasings sent as the list form of `text` (paraphrase,
  fuzzy_decision, crosslingual): EN 0.870, overall 0.883.
- The context header in the embedding is worth +1.3 EN (0.854 without it), recency +12.5,
  fuzzy_decision +2.8; no category loses more than 0.2.
- Recency (0.634) is still the weakest category: "latest X" is a date question, not a
  similarity one (out of scope here).

## find-one-ranking (2026-10-08)

A question (not an id, a quoted phrase, one word or `order`) is one ranking of `text` and `related`
rows, reranked, after the `name` rows (a2kay-t053). Same corpus and judgments; the baseline file now
holds this run.

| slice | before | after |
|---|---:|---:|
| overall nDCG@10 (108) | 0.880 | 0.881 |
| overall MRR | 0.923 | 0.915 |
| paraphrase | 0.841 | 0.849 |
| name_script | 0.950 | 0.978 |
| recency | 0.679 | **0.658** |
| every other category | | within 0.5 points |
| p50 / p95 ms | 554 / 762 | 518 / 681 |

- Recency is down 2.1 points, past the 1-point gate, from one query: `r04` "what happened in the
  last few days" had one answer at rank 3 by chance (every row `related`, no date signal) and now has
  none. Recency is a date question, not a similarity one; accepted, not tuned for.
- Queries that moved over 0.05: `x02` 0.76 → 0.65, `x06` 0.71 → 0.91, `n01` 0.84 → 0.98, `r04`
  0.25 → 0.
- The fictional corpus has no long word-soup documents, so it cannot show the gain this change is
  for. The 40-question eval on a copy of the real vault does (local only, never committed): first
  row 20 → 26 of 40, MRR 0.60 → 0.71, paraphrased facts deep in a body 0.48 → 0.71.

## Warm report (the baseline)

- Mode: **warm (BM25 + embeddings)**
- Commit: `8255a43` · embedding model: `ggml-org/embeddinggemma-300m-q8_0`
- Corpus: **short**, 378 entities (98 anchors, 280 filler), 773 chunks
- Chunk characters: p10 13 · p50 39 · p90 221 · max 354
- Rerank `bge-reranker-v2-m3`: max_tokens 256 · pairs per find p50 12 (max 12) · passage characters p10 49 / p50 201 / p90 322
- Rerank `mmarco-mminilm`: max_tokens 256 · pairs per find p50 30 (max 30) · passage characters p10 50 / p50 202 / p90 318
- Load average (1 min) at start 1.29, at end 6.89
- Queries: 108 · total runtime 182.4 s (vault build 88.8 s)
- Metrics: nDCG@10 (gain 2^g-1), Recall@20 and MRR over the answer set (grade >= 2)

### By category

| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.975 | 1.000 | 3.1 | 1322.2 |
| exact_phrase | 10 | 0.876 | 0.767 | 1.000 | 2.6 | 4.1 |
| keyword | 12 | 0.886 | 0.958 | 0.931 | 281.1 | 1888.5 |
| paraphrase | 14 | 0.782 | 0.976 | 0.876 | 1105.2 | 1809.3 |
| crosslingual | 19 | 0.936 | 1.000 | 0.974 | 881.0 | 1306.6 |
| name_script | 6 | 0.974 | 1.000 | 1.000 | 608.9 | 817.4 |
| fuzzy_decision | 11 | 0.818 | 1.000 | 0.806 | 993.8 | 1271.6 |
| multihop | 8 | 0.830 | 0.938 | 0.854 | 756.0 | 1071.3 |
| recency | 8 | 0.563 | 0.833 | 0.493 | 701.8 | 1138.1 |
| decoy | 10 | 0.967 | 1.000 | 1.000 | 755.4 | 1138.4 |
| **overall** | 108 | 0.858 | 0.951 | 0.903 | 803.9 | 1621.3 |

### By query language

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| en | 93 | 0.839 | 0.944 | 0.893 | 807.1 | 1758.8 |
| ru | 15 | 0.975 | 1.000 | 0.967 | 756.1 | 1339.1 |

### By category, English queries only (the headline)

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.975 | 1.000 | 3.1 | 1322.2 |
| exact_phrase | 8 | 0.845 | 0.708 | 1.000 | 2.5 | 4.1 |
| keyword | 10 | 0.863 | 0.950 | 0.917 | 281.1 | 1888.5 |
| paraphrase | 14 | 0.782 | 0.976 | 0.876 | 1105.2 | 1809.3 |
| crosslingual | 12 | 0.928 | 1.000 | 1.000 | 912.0 | 1306.6 |
| name_script | 3 | 0.954 | 1.000 | 1.000 | 608.9 | 683.0 |
| fuzzy_decision | 11 | 0.818 | 1.000 | 0.806 | 993.8 | 1271.6 |
| multihop | 8 | 0.830 | 0.938 | 0.854 | 756.0 | 1071.3 |
| recency | 7 | 0.500 | 0.810 | 0.421 | 782.7 | 1138.1 |
| decoy | 10 | 0.967 | 1.000 | 1.000 | 755.4 | 1138.4 |

### The 10 worst queries (by nDCG@10)

#### r04 · recency · `what happened in the last few days`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `research/5` Checkout outage postmortem [related, g0]; `journal/2026-08-21` Planned checkout maintenance [related, g0]; `conversation/call-2026-08-15-outage-review` Outage review [related, g0]; `assessment/49` Переезд — день 31 [related, g0]; `journal/2026-08-07` Переезд — день 22 [related, g0]

Missed answers: `journal/2026-09-29` Письменные стендапы — неделя первая; `journal/2026-09-27` Огород — конец сезона; `inbox/5` Голосовая заметка от Робина Вейла; `decision/24` Make an offer to Kai

#### r05 · recency · `most recent interview`

nDCG@10 0.083 · Recall@20 1.000 · MRR 0.077 · 20 rows

Returned (top 5): `conversation/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]; `conversation/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g1]; `conversation/call-2026-03-12-0800-1` Episode 3 edit [related, g0]; `conversation/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g0]; `conversation/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g0]

#### x04 · paraphrase · `guide for people joining the org`

nDCG@10 0.098 · Recall@20 1.000 · MRR 0.100 · 20 rows

Returned (top 5): `org/1` Acme [related, g0]; `person/9` Gus Fenwick [related, g0]; `org/6` Coinwell [related, g0]; `person/5` Oren Sallow [related, g0]; `person/4` Tessa Quill [related, g0]

#### r06 · recency · `most recent Harbor update`

nDCG@10 0.296 · Recall@20 0.667 · MRR 0.200 · 20 rows

Returned (top 5): `person/2` Robin Vale [partial, g0]; `journal/2026-07-10` Harbor sync notes [related, g1]; `conversation/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g1]; `project/1` Harbor offline sync [related, g1]; `conversation/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g3]

Missed answers: `journal/2026-09-18` После созвона с Робином

#### f08 · fuzzy_decision · `what was decided about the offsite`

nDCG@10 0.347 · Recall@20 1.000 · MRR 0.111 · 20 rows

Returned (top 5): `decision/2` SQLite as the on-device store [related, g0]; `decision/1` Merge concurrent edits with CRDTs [related, g0]; `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g0]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `decision/25` Config changes go to one region first [related, g0]

#### k12 · keyword · `slides`

nDCG@10 0.356 · Recall@20 1.000 · MRR 0.167 · 13 rows

Returned (top 5): `journal/2026-05-18` Family album 5 [text, g0]; `journal/2026-06-22` Scanning batch 28 [text, g0]; `journal/2026-09-19` Scanning batch 34 [text, g0]; `decision/47` Scanner settings [text, g0]; `journal/2026-07-07` Scanner settings [text, g0]

#### x07 · paraphrase · `roll settings out gradually by geography`

nDCG@10 0.356 · Recall@20 1.000 · MRR 0.167 · 20 rows

Returned (top 5): `conversation/call-2026-04-28-1500-20` Scanner settings [related, g0]; `inbox/30` Scanner settings [related, g0]; `decision/47` Scanner settings [related, g0]; `decision/48` Scanner settings [related, g0]; `journal/2026-05-18` Family album 5 [related, g0]

#### m03 · multihop · `calls with the person who owns the SSO project`

nDCG@10 0.369 · Recall@20 0.500 · MRR 0.333 · 20 rows

Returned (top 5): `person/1` Sable Northwind [related, g0]; `person/5` Oren Sallow [related, g1]; `conversation/call-2026-07-20-sso-oren` SSO scoping with Oren [related, g3]; `project/4` Single sign-on rollout for Contoso [related, g1]; `project/1` Harbor offline sync [related, g0]

Missed answers: `conversation/call-2026-08-15-outage-review` Outage review

#### x09 · paraphrase · `faster reports for the analytics customer`

nDCG@10 0.487 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `assessment/3` Monday dashboards will load in under two seconds [related, g2]; `org/3` Contoso [related, g1]; `decision/8` Adopt a columnar engine for reporting [related, g2]; `journal/2026-06-20` Атлас — первые замеры [related, g0]; `decision/9` Partition fact tables by day [related, g0]

#### f09 · fuzzy_decision · `did we pick a candidate`

nDCG@10 0.555 · Recall@20 1.000 · MRR 0.250 · 20 rows

Returned (top 5): `person/10` Kai Brightwater [related, g1]; `person/9` Gus Fenwick [related, g0]; `journal/2026-09-12` Мысли после собеседований [related, g1]; `decision/24` Make an offer to Kai [related, g3]; `decision/29` Episode 21 notes [related, g0]

### The worst query of every other category

#### e10 · exact_id · `Churn drivers`

nDCG@10 0.761 · Recall@20 0.750 · MRR 1.000 · 20 rows

Returned (top 5): `research/3` Почему уходят клиенты Zephyr [name, g3]; `conversation/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g2]; `person/4` Tessa Quill [related, g0]; `conversation/call-2026-07-08-1000-38` Грузчики [related, g0]; `conversation/call-2026-08-26-1700-39` Грузчики [related, g0]

Missed answers: `assessment/9` Клиенты уходят из-за отсутствия работы без сети

#### p03 · exact_phrase · `"pool-size-zero"`

nDCG@10 0.674 · Recall@20 0.333 · MRR 1.000 · 1 rows

Returned (top 5): `decision/25` Config changes go to one region first [text, g3]

Missed answers: `assessment/11` A schema check on config would have blocked the…; `research/5` Checkout outage postmortem

#### c11 · crosslingual · `конфликты при одновременном редактировании`

nDCG@10 0.710 · Recall@20 1.000 · MRR 0.500 · 20 rows

Returned (top 5): `decision/20` Resolve design-file conflicts with branches [related, g1]; `decision/1` Merge concurrent edits with CRDTs [related, g3]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `journal/2026-08-05` Tunnel test day [related, g0]; `journal/2026-07-10` Harbor sync notes [related, g0]

#### n04 · name_script · `Lev Arkhipov`

nDCG@10 0.930 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `person/3` Lev Arkhipov [name, g3]; `project/2` Миграция биллинга на Coinwell [text, g1]; `inbox/6` Заметка Льва про архив [related, g2]; `conversation/call-2026-08-27-ledger-tax-ivo` Звонок с Иво про налог [related, g0]; `inbox/27` Opening repertoire [related, g0]

#### d01 · decoy · `cache TTL for the API gateway`

nDCG@10 0.843 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `research/1` API gateway caching [partial, g2]; `decision/22` Gateway cache TTL of 300 seconds for catalogue … [partial, g3]; `assessment/7` A five-minute cache will absorb seventy percent… [related, g1]; `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g0]; `journal/2026-07-10` Harbor sync notes [related, g0]
