# Retrieval eval — baseline on main (2026-10-05)

The ranking-quality baseline of `find(text=...)` as it is on main, before any retrieval
upgrade. Every planned change — multilingual embeddings, a reranker, query rewriting,
contextual or entity-aware chunks, learned sparse retrieval, graph expansion — re-runs
`make eval-retrieval` and reports its delta against the tables below. A change to the
corpus or the judgments re-records this file.

- **What runs.** `tests/retrieval_eval/`: a seeded, fictional, bilingual vault — 98
  hand-written anchors (English, Russian, mixed; names in both scripts; linked projects,
  decisions, claims, calls, journals, captures; near-duplicate decoys) and 280 filler
  entities on topics no query asks about. 108 queries in ten categories, each judged
  0-3 per entity with a reason (`queries.yml`). Each query is one call of the `find`
  verb in-process (`GraphRouter.query(text=..., limit=20)`).
- **Code measured.** Commit `7db8172` is main `9b4e4df` plus this benchmark; no search
  code differs from main.
- **Mode.** Warm: the lexical index is built and every chunk embedded first, as a served
  index is once search-warm has drained. The cold (keyword-only) numbers follow the
  warm report, for scale.
- **Metrics.** nDCG@10 with gain `2^g - 1`; Recall@20 and MRR over the answer set
  (grade >= 2). Latency is the wall time of the verb call, per query.
- **Runtime.** `make eval-retrieval` takes ~50 s wall on a laptop, almost all of it
  embedding the 773 chunks; the 108 queries themselves take ~3-6 s. Metrics are
  deterministic run to run; latency is not (warm p95 moved 19-34 ms across five runs).
- **Full data.** `retrieval-eval-baseline.json` beside this file: every query, every
  returned row with its match tier and grade.

## What the numbers say

- **Exact and lexical work.** Ids, aliases, quoted phrases, keywords and the decoys
  (which are lexical near-duplicates) score nDCG 0.80-0.91 with MRR >= 0.91. What they
  lose is the answer set past the first row: a name hit returns the entity alone
  (`e10 Churn drivers`: its three findings never come back), and a phrase finds only the
  note that spells it (`p03`).
- **Cross-lingual is the floor: nDCG 0.13.** `bge-small-en-v1.5` embeds English only, the
  porter stemmer and the stopword list are English only, so an English query never
  reaches a Russian note and vice versa. 11 of 19 queries score 0 — of the 16 zero
  queries overall, the rest are 2 paraphrase, 2 recency, 1 fuzzy (so the "ten worst"
  list below, ties broken by recall then id, is all cross-lingual; the section after it
  shows each other category's worst).
- **Embeddings carry paraphrase.** Paraphrase nDCG goes 0.32 cold -> 0.54 warm and MRR
  0.28 -> 0.59; fuzzy "what did we decide" 0.55 -> 0.64. The rest barely move.
- **Multi-hop (0.28) and recency (0.28) are structural misses.** `find(text=...)` has no
  notion of "the project Robin owns" or of "latest": the right entity comes back only
  when it happens to share words with the query. These need a query planner or graph
  expansion, not a better embedding.
- **The related tier is all-or-nothing.** It answers only when no name or text hit
  exists, so one lexical hit shuts out every semantic answer. 15 queries return only
  name/text rows and still miss answers: `k04 connection pool` returns 1 row of 3
  answers, `n02 Robin Vale` misses both notes that spell him `Робин Вейл`, `c16`
  finds the Russian standup note and never its English twin.
- **Latency is not the constraint.** p50 16-20 ms, p95 19-34 ms warm on 378 entities; ~2 ms
  for exact-only queries, which never embed.

## Warm report (the baseline)

- Mode: **warm (BM25 + embeddings)**
- Commit: `7db8172` · embedding model: `BAAI/bge-small-en-v1.5`
- Corpus: 378 entities (98 anchors, 280 filler), 773 chunks
- Queries: 108 · total runtime 39.8 s (vault build 36.3 s)
- Metrics: nDCG@10 (gain 2^g-1), Recall@20 and MRR over the answer set (grade >= 2)

### By category

| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.874 | 0.925 | 1.000 | 2.1 | 16.8 |
| exact_phrase | 10 | 0.876 | 0.767 | 1.000 | 1.9 | 2.3 |
| keyword | 12 | 0.804 | 0.806 | 0.927 | 14.8 | 16.0 |
| paraphrase | 14 | 0.543 | 0.743 | 0.594 | 20.6 | 22.9 |
| crosslingual | 19 | 0.134 | 0.123 | 0.221 | 18.4 | 21.3 |
| name_script | 6 | 0.822 | 0.750 | 1.000 | 12.0 | 14.7 |
| fuzzy_decision | 11 | 0.638 | 0.818 | 0.568 | 17.1 | 18.3 |
| multihop | 8 | 0.277 | 0.331 | 0.245 | 18.6 | 21.3 |
| recency | 8 | 0.277 | 0.354 | 0.150 | 18.4 | 20.5 |
| decoy | 10 | 0.905 | 0.950 | 0.914 | 15.3 | 20.5 |
| **overall** | 108 | 0.581 | 0.628 | 0.632 | 17.2 | 21.4 |

### The 10 worst queries (by nDCG@10)

#### c04 · crosslingual · `when do we switch over to the new billing system`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `decision/14` Annual billing gets two months free [related, g0]; `capture/4` Port wine as a client gift [related, g0]; `decision/13` Lower the DNS TTL of the talk site to 60 seconds [related, g0]; `call/call-2026-09-04-interview-kai` Interview with Kai Brightwater [related, g0]; `decision/52` Winter tyre swap [related, g0]

Missed answers: `decision/5` Переключение в первый день месяца

#### c05 · crosslingual · `team offsite dates`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `project/11` Team podcast [related, g0]; `project/7` Pricing tiers experiment [related, g0]; `claim/12` Written standups save the team three hours a we… [related, g0]; `decision/15` Three plans keyed to crew size [related, g0]; `capture/4` Port wine as a client gift [related, g0]

Missed answers: `decision/16` Даты выездной встречи — 27–29 октября; `project/8` Выездная встреча команды в Порту

#### c06 · crosslingual · `where is the offsite venue`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `project/1` Harbor offline sync [related, g0]; `claim/25` Tournament pairings [related, g0]; `research/9` Endgame study [related, g0]; `decision/31` Concert programme [related, g0]; `decision/35` Concert programme [related, g0]

Missed answers: `decision/17` Площадка — бывший склад у реки

#### c07 · crosslingual · `drip irrigation for the tomatoes`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `capture/1` Watering rota for the office plants [related, g0]; `decision/40` Flour order [related, g0]; `capture/19` Baking day 25 [related, g0]; `decision/38` Baking day 25 [related, g0]; `call/call-2026-04-23-0900-9` Oven temperature notes [related, g0]

Missed answers: `decision/12` Капельный полив вместо ручного; `project/5` Балконный огород

#### c08 · crosslingual · `first tomato harvest`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `call/call-2026-04-23-0900-9` Oven temperature notes [related, g0]; `decision/36` Starter feeding log [related, g0]; `journal/2026-05-27` Starter feeding log [related, g0]; `journal/2026-06-10` Starter feeding log [related, g0]; `call/call-2026-08-23-1400-10` Starter feeding log [related, g0]

Missed answers: `journal/2026-07-18` Огород — первый урожай

#### c11 · crosslingual · `конфликты при одновременном редактировании`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `journal/2026-09-12` Мысли после собеседований [related, g0]; `capture/55` Переезд — день 23 [related, g0]; `decision/4` Округление сумм по банковскому правилу [related, g0]; `call/call-2026-06-20-0800-26` Программа концерта [related, g0]; `journal/2026-03-21` Программа концерта [related, g0]

Missed answers: `decision/1` Merge concurrent edits with CRDTs

#### c12 · crosslingual · `кэширование ответов шлюза`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `project/19` Шахматный клуб [related, g0]; `claim/9` Клиенты уходят из-за отсутствия работы без сети [related, g0]; `decision/75` Ключи и показания [related, g0]; `capture/56` Ключи и показания [related, g0]; `project/20` Переезд в новую квартиру [related, g0]

Missed answers: `decision/22` Gateway cache TTL of 300 seconds for catalogue …; `research/1` API gateway caching; `claim/7` A five-minute cache will absorb seventy percent…

#### c14 · crosslingual · `причина сбоя оформления заказа`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `claim/9` Клиенты уходят из-за отсутствия работы без сети [related, g0]; `capture/55` Переезд — день 23 [related, g0]; `research/15` Грузчики [related, g0]; `capture/53` Мебель в гостиную [related, g0]; `journal/2026-09-27` Огород — конец сезона [related, g0]

Missed answers: `research/5` Checkout outage postmortem; `claim/11` A schema check on config would have blocked the…; `call/call-2026-08-15-outage-review` Outage review

#### c15 · crosslingual · `векторная база данных`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `journal/2026-09-12` Мысли после собеседований [related, g0]; `call/call-2026-09-11-interview-petr` Собеседование с Петром Гусаковым [related, g0]; `person/3` Lev Arkhipov [related, g0]; `journal/2026-07-10` Harbor sync notes [related, g0]; `decision/16` Даты выездной встречи — 27–29 октября [related, g0]

Missed answers: `research/2` Choosing a vector database; `decision/23` Use an embedded vector index

#### c17 · crosslingual · `billing dry run results`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `decision/14` Annual billing gets two months free [related, g0]; `capture/12` Microphone setup [related, g0]; `capture/4` Port wine as a client gift [related, g0]; `call/call-2026-03-12-0800-1` Episode 3 edit [related, g0]; `capture/9` Episode 30 edit [related, g0]

Missed answers: `journal/2026-09-22` Пробный прогон биллинга

### The worst query of every other category

#### e10 · exact_id · `Churn drivers`

nDCG@10 0.599 · Recall@20 0.250 · MRR 1.000 · 1 rows

Returned (top 5): `research/3` Почему уходят клиенты Zephyr [name, g3]

Missed answers: `claim/9` Клиенты уходят из-за отсутствия работы без сети; `claim/10` Price is not the main reason small crews leave; `call/call-2026-09-09-churn-tessa` Churn interviews readout with Tessa

#### p03 · exact_phrase · `"pool-size-zero"`

nDCG@10 0.674 · Recall@20 0.333 · MRR 1.000 · 1 rows

Returned (top 5): `decision/25` Config changes go to one region first [text, g3]

Missed answers: `claim/11` A schema check on config would have blocked the…; `research/5` Checkout outage postmortem

#### k12 · keyword · `slides`

nDCG@10 0.315 · Recall@20 1.000 · MRR 0.125 · 13 rows

Returned (top 5): `journal/2026-05-18` Family album 5 [text, g0]; `decision/47` Scanner settings [text, g0]; `journal/2026-06-22` Scanning batch 28 [text, g0]; `decision/46` Family album 21 [text, g0]; `journal/2026-09-19` Scanning batch 34 [text, g0]

#### x06 · paraphrase · `why could customers not pay for most of an hour in mid-August`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `decision/14` Annual billing gets two months free [related, g0]; `claim/6` Two free months will double prepaid signups [related, g0]; `journal/2026-08-21` Planned checkout maintenance [related, g0]; `claim/1` Field crews spend over two hours a day without … [related, g0]; `project/1` Harbor offline sync [related, g0]

Missed answers: `research/5` Checkout outage postmortem; `call/call-2026-08-15-outage-review` Outage review

#### n01 · name_script · `Робин Вейл`

nDCG@10 0.471 · Recall@20 0.667 · MRR 1.000 · 20 rows

Returned (top 5): `capture/5` Голосовая заметка от Робина Вейла [related, g2]; `journal/2026-09-18` После созвона с Робином [related, g2]; `project/18` Домашняя выпечка [related, g0]; `capture/54` Мебель в гостиную [related, g0]; `capture/53` Мебель в гостиную [related, g0]

Missed answers: `person/2` Robin Vale

#### f08 · fuzzy_decision · `what was decided about the offsite`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `decision/1` Merge concurrent edits with CRDTs [related, g0]; `research/9` Endgame study [related, g0]; `capture/25` Endgame study [related, g0]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g0]; `research/3` Почему уходят клиенты Zephyr [related, g0]

Missed answers: `decision/16` Даты выездной встречи — 27–29 октября; `decision/17` Площадка — бывший склад у реки

#### m04 · multihop · `decisions for the Zephyr client`

nDCG@10 0.053 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `company/4` Zephyr [related, g1]; `research/3` Почему уходят клиенты Zephyr [related, g0]; `capture/5` Голосовая заметка от Робина Вейла [related, g0]; `capture/4` Port wine as a client gift [related, g0]; `project/1` Harbor offline sync [related, g1]

Missed answers: `decision/1` Merge concurrent edits with CRDTs; `decision/2` SQLite as the on-device store; `decision/3` Exponential backoff for replaying queued edits; `decision/14` Annual billing gets two months free; `decision/15` Three plans keyed to crew size; `decision/20` Resolve design-file conflicts with branches; `decision/21` Высококонтрастная тема по умолчанию

#### r03 · recency · `newest decision on the billing migration`

nDCG@10 0.000 · Recall@20 0.000 · MRR 0.000 · 20 rows

Returned (top 5): `decision/14` Annual billing gets two months free [related, g0]; `capture/4` Port wine as a client gift [related, g0]; `project/7` Pricing tiers experiment [related, g0]; `company/6` Coinwell [related, g0]; `journal/2026-08-21` Planned checkout maintenance [related, g0]

Missed answers: `decision/7` НДС считаем от итоговой суммы счёта

#### d04 · decoy · `how did we resolve sync conflicts in Harbor`

nDCG@10 0.508 · Recall@20 1.000 · MRR 0.143 · 20 rows

Returned (top 5): `journal/2026-07-10` Harbor sync notes [related, g1]; `project/1` Harbor offline sync [related, g1]; `decision/20` Resolve design-file conflicts with branches [related, g0]; `call/call-2026-06-11-harbor-kickoff` Harbor kickoff with Robin [related, g0]; `call/call-2026-09-17-harbor-demo-prep` Harbor demo prep with Robin [related, g1]

## Cold report (keyword only, no embeddings), for scale

| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|
| exact_id | 10 | 0.874 | 0.925 | 1.000 | 1.8 | 3.0 |
| exact_phrase | 10 | 0.876 | 0.767 | 1.000 | 1.8 | 2.3 |
| keyword | 12 | 0.802 | 0.806 | 0.925 | 1.9 | 2.5 |
| paraphrase | 14 | 0.315 | 0.514 | 0.279 | 4.7 | 8.0 |
| crosslingual | 19 | 0.143 | 0.149 | 0.237 | 2.2 | 5.6 |
| name_script | 6 | 0.757 | 0.611 | 1.000 | 2.3 | 2.6 |
| fuzzy_decision | 11 | 0.552 | 0.727 | 0.485 | 2.5 | 4.3 |
| multihop | 8 | 0.244 | 0.250 | 0.174 | 2.2 | 3.9 |
| recency | 8 | 0.237 | 0.354 | 0.129 | 2.6 | 3.9 |
| decoy | 10 | 0.870 | 0.850 | 0.900 | 2.4 | 2.7 |
| **overall** | 108 | 0.532 | 0.571 | 0.577 | 2.3 | 5.4 |
