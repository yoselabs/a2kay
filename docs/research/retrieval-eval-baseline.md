# Retrieval eval — baseline with find-fuzzy-tier (2026-10-06)

The ranking-quality baseline of `find(text=...)` as find-fuzzy-tier ships it: the related tier
fills the page, bge-m3 (GGUF Q8_0 on llama.cpp, Metal) embeds each chunk under its context
header, a graph leg, and the bge-reranker-v2-m3 cross-encoder (MPS) on by default. Every later
retrieval change re-runs `make eval-retrieval` and reports its delta against the tables below. A
change to the corpus or the judgments re-records this file. The previous baseline (main before
the change, bge-small-en-v1.5, no reranker) is in git history (`20c15af`, re-recorded `b24c9cf`).

- **What runs.** `tests/retrieval_eval/`: a seeded, fictional, bilingual vault — 98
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
- **Full data.** `retrieval-eval-baseline.json` beside this file.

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

## Warm report (the baseline)

- Mode: **warm (BM25 + embeddings)**
- Commit: `a32ffd0` · embedding model: `ggml-org/bge-m3-q8_0`
- Corpus: 378 entities (98 anchors, 280 filler), 773 chunks
- Queries: 108 · total runtime 69.7 s (vault build 7.3 s)
- Metrics: nDCG@10 (gain 2^g-1), Recall@20 and MRR over the answer set (grade >= 2)

### By category

| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.950 | 1.000 | 1.8 | 605.4 |
| exact_phrase | 10 | 0.876 | 0.767 | 1.000 | 1.3 | 1.7 |
| keyword | 12 | 0.892 | 0.958 | 0.929 | 10.6 | 685.6 |
| paraphrase | 14 | 0.841 | 0.876 | 0.940 | 539.5 | 775.9 |
| crosslingual | 19 | 0.949 | 1.000 | 0.974 | 594.1 | 754.2 |
| name_script | 6 | 0.950 | 1.000 | 1.000 | 504.5 | 805.5 |
| fuzzy_decision | 11 | 0.838 | 1.000 | 0.851 | 712.4 | 809.1 |
| multihop | 8 | 0.838 | 1.000 | 0.830 | 695.1 | 795.2 |
| recency | 8 | 0.679 | 0.938 | 0.608 | 558.1 | 729.4 |
| decoy | 10 | 0.986 | 1.000 | 1.000 | 574.5 | 751.2 |
| **overall** | 108 | 0.880 | 0.948 | 0.923 | 553.5 | 761.7 |

### By query language

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| en | 93 | 0.867 | 0.940 | 0.916 | 553.5 | 761.7 |
| ru | 15 | 0.960 | 1.000 | 0.967 | 572.3 | 805.5 |

### By category, English queries only (the headline)

| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.890 | 0.950 | 1.000 | 1.8 | 605.4 |
| exact_phrase | 8 | 0.845 | 0.708 | 1.000 | 1.2 | 1.7 |
| keyword | 10 | 0.871 | 0.950 | 0.914 | 10.6 | 685.6 |
| paraphrase | 14 | 0.841 | 0.876 | 0.940 | 539.5 | 775.9 |
| crosslingual | 12 | 0.955 | 1.000 | 1.000 | 576.7 | 754.2 |
| name_script | 3 | 0.954 | 1.000 | 1.000 | 486.8 | 504.5 |
| fuzzy_decision | 11 | 0.838 | 1.000 | 0.851 | 712.4 | 809.1 |
| multihop | 8 | 0.838 | 1.000 | 0.830 | 695.1 | 795.2 |
| recency | 7 | 0.634 | 0.929 | 0.552 | 564.9 | 729.4 |
| decoy | 10 | 0.986 | 1.000 | 1.000 | 574.5 | 751.2 |

### The 10 worst queries (by nDCG@10)

### f08 · fuzzy_decision · `what was decided about the offsite`

nDCG@10 0.177 · Recall@20 1.000 · MRR 0.111 · 20 rows

Returned (top 5): `decision/2` SQLite as the on-device store [related, g0]; `decision/1` Merge concurrent edits with CRDTs [related, g0]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `decision/25` Config changes go to one region first [related, g0]; `decision/24` Make an offer to Kai [related, g0]

### r04 · recency · `what happened in the last few days`

nDCG@10 0.246 · Recall@20 0.500 · MRR 0.333 · 20 rows

Returned (top 5): `research/5` Checkout outage postmortem [related, g0]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g0]; `journal/2026-09-27` Огород — конец сезона [related, g3]; `journal/2026-08-21` Planned checkout maintenance [related, g0]; `decision/25` Config changes go to one region first [related, g0]

Missed answers: `journal/2026-09-29` Письменные стендапы — неделя первая; `decision/24` Make an offer to Kai

### r06 · recency · `most recent Harbor update`

nDCG@10 0.322 · Recall@20 1.000 · MRR 0.200 · 20 rows

Returned (top 5): `journal/2026-07-10` Harbor sync notes [related, g1]; `person/2` Robin Vale [related, g0]; `project/1` Harbor offline sync [related, g1]; `call/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g1]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g3]

### k12 · keyword · `slides`

nDCG@10 0.333 · Recall@20 1.000 · MRR 0.143 · 13 rows

Returned (top 5): `journal/2026-05-18` Family album 5 [text, g0]; `journal/2026-06-22` Scanning batch 28 [text, g0]; `journal/2026-09-19` Scanning batch 34 [text, g0]; `decision/47` Scanner settings [text, g0]; `journal/2026-07-07` Scanner settings [text, g0]

### x07 · paraphrase · `roll settings out gradually by geography`

nDCG@10 0.356 · Recall@20 1.000 · MRR 0.167 · 20 rows

Returned (top 5): `call/call-2026-04-28-1500-20` Scanner settings [related, g0]; `capture/30` Scanner settings [related, g0]; `decision/48` Scanner settings [related, g0]; `journal/2026-07-07` Scanner settings [related, g0]; `decision/47` Scanner settings [related, g0]

### m03 · multihop · `calls with the person who owns the SSO project`

nDCG@10 0.392 · Recall@20 1.000 · MRR 0.143 · 20 rows

Returned (top 5): `call/call-2026-08-10-pricing-robin` Pricing review with Robin [related, g0]; `call/call-2026-09-11-interview-petr` Собеседование с Петром Гусаковым [related, g0]; `call/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g0]; `call/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g0]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]

### r05 · recency · `most recent interview`

nDCG@10 0.541 · Recall@20 1.000 · MRR 0.333 · 20 rows

Returned (top 5): `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]; `call/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g1]; `call/call-2026-09-11-interview-petr` Собеседование с Петром Гусаковым [related, g3]; `claim/10` Price is not the main reason small crews leave [related, g0]; `person/12` Mila Thornbury [related, g0]

### f09 · fuzzy_decision · `did we pick a candidate`

nDCG@10 0.555 · Recall@20 1.000 · MRR 0.250 · 20 rows

Returned (top 5): `person/10` Kai Brightwater [related, g1]; `person/9` Gus Fenwick [related, g0]; `journal/2026-09-12` Мысли после собеседований [related, g1]; `decision/24` Make an offer to Kai [related, g3]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g0]

### m05 · multihop · `who owns the project that chose SQLite on the handset`

nDCG@10 0.635 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `project/1` Harbor offline sync [related, g2]; `decision/2` SQLite as the on-device store [related, g1]; `project/10` Mobile app redesign [related, g0]; `project/3` Atlas analytics warehouse [related, g0]; `project/7` Pricing tiers experiment [related, g0]

### p03 · exact_phrase · `"pool-size-zero"`

nDCG@10 0.674 · Recall@20 0.333 · MRR 1.000 · 1 rows

Returned (top 5): `decision/25` Config changes go to one region first [text, g3]

Missed answers: `claim/11` A schema check on config would have blocked the…; `research/5` Checkout outage postmortem

### The worst query of every other category

### e10 · exact_id · `Churn drivers`

nDCG@10 0.761 · Recall@20 0.500 · MRR 1.000 · 20 rows

Returned (top 5): `research/3` Почему уходят клиенты Zephyr [name, g3]; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa [related, g2]; `person/4` Tessa Quill [related, g0]; `call/call-2026-05-03-1000-40` Грузчики [related, g0]; `call/call-2026-07-08-1000-38` Грузчики [related, g0]

Missed answers: `claim/9` Клиенты уходят из-за отсутствия работы без сети; `claim/10` Price is not the main reason small crews leave

### c11 · crosslingual · `конфликты при одновременном редактировании`

nDCG@10 0.710 · Recall@20 1.000 · MRR 0.500 · 20 rows

Returned (top 5): `decision/20` Resolve design-file conflicts with branches [related, g1]; `decision/1` Merge concurrent edits with CRDTs [related, g3]; `decision/3` Exponential backoff for replaying queued edits [related, g0]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g0]; `journal/2026-07-10` Harbor sync notes [related, g0]

### n01 · name_script · `Робин Вейл`

nDCG@10 0.838 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `capture/5` Голосовая заметка от Робина Вейла [text, g2]; `person/2` Robin Vale [related, g3]; `project/7` Pricing tiers experiment [related, g0]; `journal/2026-09-18` После созвона с Робином [related, g2]; `project/10` Mobile app redesign [related, g0]

### d02 · decoy · `DNS TTL change for the talk site`

nDCG@10 0.959 · Recall@20 1.000 · MRR 1.000 · 20 rows

Returned (top 5): `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g3]; `decision/22` Gateway cache TTL of 300 seconds for catalogue … [related, g0]; `decision/25` Config changes go to one region first [related, g0]; `claim/11` A schema check on config would have blocked the… [related, g0]; `call/call-2026-04-25-1800-24` Chain replacement [related, g0]

