# Retrieval eval — baseline with find-fuzzy-tier (2026-10-06)

The ranking-quality baseline of `find(text=...)` as find-fuzzy-tier ships it: the related tier
fills the page, bge-m3 (GGUF Q8_0 on llama.cpp, Metal) embeds each chunk under its context
header, a graph leg, and the bge-reranker-v2-m3 cross-encoder (MPS) on by default. Every later
retrieval change re-runs `just eval retrieval` and reports its delta against the tables below. A
change to the corpus or the judgments re-records this file. The previous baseline (main before
the change, bge-small-en-v1.5, no reranker) is in git history (`20c15af`, re-recorded `b24c9cf`).

- **What runs.** `evals/retrieval/`: a seeded, fictional, bilingual vault — 98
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
- Commit: `d18435c` · embedding model: `ggml-org/embeddinggemma-300m-q8_0`
- Corpus: 378 entities (98 anchors, 280 filler), 773 chunks
- Queries: 108 · total runtime 60.6 s (vault build 4.2 s)
- Metrics: nDCG@10 (gain 2^g-1), Recall@20 and MRR over the answer set (grade >= 2)

### By category

| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.950 | 1.000 | 2.4 | 524.4 |
| exact_phrase | 10 | 0.876 | 0.767 | 1.000 | 2.3 | 3.4 |
| keyword | 12 | 0.892 | 0.958 | 0.927 | 11.4 | 762.4 |
| paraphrase | 14 | 0.849 | 0.964 | 0.905 | 518.2 | 768.1 |
| crosslingual | 19 | 0.946 | 1.000 | 0.974 | 552.9 | 715.7 |
| name_script | 6 | 0.978 | 1.000 | 1.000 | 500.8 | 627.5 |
| fuzzy_decision | 11 | 0.836 | 1.000 | 0.850 | 608.4 | 756.0 |
| multihop | 8 | 0.839 | 1.000 | 0.830 | 573.1 | 619.0 |
| recency | 8 | 0.658 | 0.833 | 0.567 | 472.4 | 668.0 |
| decoy | 10 | 0.981 | 1.000 | 1.000 | 477.6 | 668.8 |
| **overall** | 108 | 0.881 | 0.952 | 0.915 | 517.9 | 680.7 |

### By query language

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| en | 93 | 0.867 | 0.944 | 0.907 | 514.1 | 715.7 |
| ru | 15 | 0.967 | 1.000 | 0.967 | 532.7 | 627.5 |

### By category, English queries only (the headline)

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.950 | 1.000 | 2.4 | 524.4 |
| exact_phrase | 8 | 0.845 | 0.708 | 1.000 | 2.3 | 3.4 |
| keyword | 10 | 0.871 | 0.950 | 0.912 | 11.4 | 762.4 |
| paraphrase | 14 | 0.849 | 0.964 | 0.905 | 518.2 | 768.1 |
| crosslingual | 12 | 0.955 | 1.000 | 1.000 | 556.0 | 715.7 |
| name_script | 3 | 0.963 | 1.000 | 1.000 | 500.8 | 550.7 |
| fuzzy_decision | 11 | 0.836 | 1.000 | 0.850 | 608.4 | 756.0 |
| multihop | 8 | 0.839 | 1.000 | 0.830 | 573.1 | 619.0 |
| recency | 7 | 0.609 | 0.810 | 0.505 | 472.4 | 668.0 |
| decoy | 10 | 0.981 | 1.000 | 1.000 | 477.6 | 668.8 |

### The 10 worst queries (by nDCG@10)

#### r04 · recency · `what happened in the last few days`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `research/5` Checkout outage postmortem [related, g0]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g0]; `call/call-2026-08-15-outage-review` Outage review [related, g0]; `journal/2026-08-21` Planned checkout maintenance [related, g0]; `decision/25` Config changes go to one region first [related, g0]

Missed answers: `journal/2026-09-29` Письменные стендапы — неделя первая; `journal/2026-09-27` Огород — конец сезона; `capture/5` Голосовая заметка от Робина Вейла; `decision/24` Make an offer to Kai

#### f08 · fuzzy_decision · `what was decided about the offsite`

nDCG@10 0.170 · Recall@20 1.000 · MRR 0.100 · 20 rows

Returned (top 5): `decision/2` SQLite as the on-device store [related, g0]; `decision/1` Merge concurrent edits with CRDTs [related, g0]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `decision/25` Config changes go to one region first [related, g0]; `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g0]

#### k12 · keyword · `slides`

nDCG@10 0.315 · Recall@20 1.000 · MRR 0.125 · 13 rows

Returned (top 5): `journal/2026-05-18` Family album 5 [text, g0]; `journal/2026-06-22` Scanning batch 28 [text, g0]; `journal/2026-09-19` Scanning batch 34 [text, g0]; `decision/47` Scanner settings [text, g0]; `journal/2026-07-07` Scanner settings [text, g0]

#### r06 · recency · `most recent Harbor update`

nDCG@10 0.322 · Recall@20 0.667 · MRR 0.200 · 20 rows

Returned (top 5): `journal/2026-07-10` Harbor sync notes [related, g1]; `person/2` Robin Vale [related, g0]; `project/1` Harbor offline sync [related, g1]; `call/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g1]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g3]

Missed answers: `journal/2026-09-18` После созвона с Робином

#### x07 · paraphrase · `roll settings out gradually by geography`

nDCG@10 0.356 · Recall@20 1.000 · MRR 0.167 · 20 rows

Returned (top 5): `call/call-2026-04-28-1500-20` Scanner settings [related, g0]; `capture/30` Scanner settings [related, g0]; `decision/48` Scanner settings [related, g0]; `journal/2026-07-07` Scanner settings [related, g0]; `decision/47` Scanner settings [related, g0]

#### m03 · multihop · `calls with the person who owns the SSO project`

nDCG@10 0.392 · Recall@20 1.000 · MRR 0.143 · 20 rows

Returned (top 5): `call/call-2026-08-10-pricing-robin` Pricing review with Robin [related, g0]; `call/call-2026-09-11-interview-petr` Собеседование с Петром Гусаковым [related, g0]; `call/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g0]; `call/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g0]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]

#### r05 · recency · `most recent interview`

nDCG@10 0.541 · Recall@20 1.000 · MRR 0.333 · 20 rows

Returned (top 5): `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]; `call/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g1]; `call/call-2026-09-11-interview-petr` Собеседование с Петром Гусаковым [related, g3]; `claim/10` Price is not the main reason small crews leave [related, g0]; `person/12` Mila Thornbury [related, g0]

#### f09 · fuzzy_decision · `did we pick a candidate`

nDCG@10 0.555 · Recall@20 1.000 · MRR 0.250 · 20 rows

Returned (top 5): `person/10` Kai Brightwater [related, g1]; `person/9` Gus Fenwick [related, g0]; `journal/2026-09-12` Мысли после собеседований [related, g1]; `decision/24` Make an offer to Kai [related, g3]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]

#### m05 · multihop · `who owns the project that chose SQLite on the handset`

nDCG@10 0.635 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `project/1` Harbor offline sync [related, g2]; `decision/2` SQLite as the on-device store [related, g1]; `project/10` Mobile app redesign [related, g0]; `project/3` Atlas analytics warehouse [related, g0]; `project/4` Single sign-on rollout for Contoso [related, g0]

#### x02 · paraphrase · `how long do we hold product listings in front of the backend before asking it again`

nDCG@10 0.653 · Recall@20 1.000 · MRR 0.500 · 20 rows

Returned (top 5): `journal/2026-07-10` Harbor sync notes [related, g0]; `decision/22` Gateway cache TTL of 300 seconds for catalogue … [related, g3]; `claim/7` A five-minute cache will absorb seventy percent… [related, g2]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `call/call-2026-03-30-0800-2` Podcast intro music [related, g0]

### The worst query of every other category

#### e10 · exact_id · `Churn drivers`

nDCG@10 0.761 · Recall@20 0.500 · MRR 1.000 · 20 rows

Returned (top 5): `research/3` Почему уходят клиенты Zephyr [name, g3]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g2]; `person/4` Tessa Quill [related, g0]; `call/call-2026-05-03-1000-40` Грузчики [related, g0]; `call/call-2026-07-08-1000-38` Грузчики [related, g0]

Missed answers: `claim/9` Клиенты уходят из-за отсутствия работы без сети; `claim/10` Price is not the main reason small crews leave

#### p03 · exact_phrase · `"pool-size-zero"`

nDCG@10 0.674 · Recall@20 0.333 · MRR 1.000 · 1 rows

Returned (top 5): `decision/25` Config changes go to one region first [text, g3]

Missed answers: `claim/11` A schema check on config would have blocked the…; `research/5` Checkout outage postmortem

#### c11 · crosslingual · `конфликты при одновременном редактировании`

nDCG@10 0.710 · Recall@20 1.000 · MRR 0.500 · 20 rows

Returned (top 5): `decision/20` Resolve design-file conflicts with branches [related, g1]; `decision/1` Merge concurrent edits with CRDTs [related, g3]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `journal/2026-07-10` Harbor sync notes [related, g0]; `journal/2026-08-05` Tunnel test day [related, g0]

#### n02 · name_script · `Robin Vale`

nDCG@10 0.933 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `person/2` Robin Vale [name, g3]; `project/7` Pricing tiers experiment [text, g1]; `project/1` Harbor offline sync [text, g1]; `project/10` Mobile app redesign [text, g1]; `capture/5` Голосовая заметка от Робина Вейла [related, g2]

#### d02 · decoy · `DNS TTL change for the talk site`

nDCG@10 0.917 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g3]; `decision/22` Gateway cache TTL of 300 seconds for catalogue … [related, g0]; `decision/25` Config changes go to one region first [related, g0]; `claim/11` A schema check on config would have blocked the… [related, g0]; `call/call-2026-04-25-1800-24` Chain replacement [related, g0]

