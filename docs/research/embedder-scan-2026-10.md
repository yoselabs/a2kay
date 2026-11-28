# Embedder scan, 2026-10: is there anything better than bge-m3?

Date: 2026-10-06 · Machine: M3 Max, 36 GB · Code: `main` @ `208a5ca`, the shipped `find` stack
(bge-reranker-v2-m3 + graph leg + context header). Only the embedder changes between runs.
This builds on `docs/research/embedder-speed-quality.md` (same harness, eval and timing rules)
and on `docs/research/retrieval-beyond-qmd.md` §2.1 and §5.

Question: is there a local embedder that beats bge-m3 (GGUF Q8_0, llama.cpp Metal) on English
first, Russian second, plus mixed EN/RU text? Or one that matches it at about twice the speed?

## Verdict

- **Keep bge-m3.** Nine candidates ran on our eval. None of them clears the ladder gate of
  +2 nDCG@10 with no English category down more than 1 point
  (`openspec/changes/archive/2026-10-06-find-fuzzy-tier/design.md:31`).
  - On the shipped stack, every candidate lands within −1.5 / +0 EN nDCG@10 of bge-m3.
  - The reranker reorders the top 30 and hides most of the difference between embedders.
- **The one real alternative is embeddinggemma-300m (GGUF Q8_0), for speed only.**
  - With the context header on (shipped config), it ties bge-m3: EN 0.866 vs 0.867,
    overall 0.879 vs 0.880.
  - It has the best first-pass recall: English Recall@20 0.944 vs 0.940, and 0.918 vs 0.880
    with the reranker off.
  - It indexes about 2.1x faster: 25 min vs 53 min for the full vault.
  - The paraphrase −1.8 from the earlier shootout disappears with the header (+0.8 now).
  - Its only regression is recency −2.4, mostly one query (r04, −0.25; the other six recency
    queries net +1.2).
  - Cost: the Gemma Terms of Use, and a 2048-token context.
- **jina-embeddings-v5-text-nano is the fastest and costs about 1 point.**
  - About 2.6x faster than bge-m3 (20 min), EN −1.0, keyword −3.3.
  - CC-BY-NC-4.0. Usable only if a2kay stays non-commercial.
- **Everything else loses on speed or quality.**
  - Qwen3-Embedding-0.6B and pplx-embed-v1-0.6b tie on quality but are about 2x *slower*.
    harrier-oss-v1-0.6b also has this cost, and its Russian collapses.
  - arctic-embed-l-v2.0, multilingual-e5-large-instruct and USER-bge-m3 cost the same as
    bge-m3 and score lower.

## Results (measured by us)

Quality: `tests/retrieval_eval` on `main` (378 fictional entities, 108 queries, 93 English),
nDCG@10.
- **Config:** shipped settings (`ctx_prefix=True`, reranker bge-reranker-v2-m3 depth 30,
  graph 1.0). The bge-m3 row was re-measured in this session and reproduces the shipped
  numbers (`design.md:72`: 0.867 / 0.854 / 0.880 / 0.960).
- **Not row-comparable with `embedder-speed-quality.md`.** That doc ran with the header *off*
  (bge-m3 EN 0.854 there). Both header-off controls run here reproduce it exactly: gemma
  0.863 / 0.876, and Qwen3 0.830 ≈ E4b's 0.833.

Speed: `bench.py`, the same 512 chunks of 1100 chars (EN + RU fictional anchors), embedded as
documents, n_batch 512, best of two passes after a warm-up. Full vault = 85M chars ÷ chars/s.

| embedder · runtime | EN | EN mono | overall | RU | paraphrase | multihop | crosslingual | worst EN category vs bge-m3 | EN R@20 (rerank off) | tokens/chunk | chunks/s | chars/s | query embed p50 / p95 ms | footprint / RSS MB | full vault, 85M chars | license |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|---|
| **bge-m3 · GGUF Q8_0 (shipped)** | **0.867** | 0.854 | **0.880** | 0.960 | 0.841 | 0.838 | 0.949 | — | 0.940 (0.880) | 346 | 24.2 (19.6 on the repeat run) | 26.7k | 7.6 / 10.7 | 715 / 1,114 | **53 min** (66) | MIT |
| embeddinggemma-300m · GGUF Q8_0 | 0.866 | 0.853 | 0.879 | 0.957 | 0.849 | 0.839 | 0.946 | recency −2.4 (1 query) | **0.944 (0.918)** | 336 | **51.7** | **56.9k** | 6.4 / 7.6 | 705 / 924 | **25 min** | Gemma Terms of Use |
| jina-embeddings-v5-text-nano-retrieval · GGUF Q8_0 | 0.857 | 0.842 | 0.871 | 0.961 | 0.824 | 0.838 | 0.948 | keyword −3.3, recency −2.4, fuzzy −2.1, paraphrase −1.6 | 0.935 (0.881) | 321 | **63.9** | **70.3k** | 3.5 / 4.5 | 496 / 619 | **20 min** | CC-BY-NC-4.0 |
| pplx-embed-v1-0.6b · GGUF Q8_0 (self-converted) | 0.864 | 0.851 | 0.878 | 0.959 | 0.846 | 0.839 | 0.949 | keyword −4.3, fuzzy −2.1 | 0.938 (0.891) | 338 | 13.2 | 14.6k | 9.9 / 15.4 | 610 / 1,050 | 97 min | MIT |
| Qwen3-Embedding-0.6B · GGUF Q8_0 (official) | 0.864 | 0.850 | 0.875 | 0.944 | 0.848 | 0.841 | 0.935 | recency −6.5, name_script −3.1 | 0.916 (0.888) | 339 | 12.9 | 14.2k | 17.9 / 24.4 | 617 / 1,064 | 100 min | Apache-2.0 |
| jina-embeddings-v5-text-small-retrieval · GGUF Q8_0 | 0.860 | 0.846 | 0.874 | 0.960 | 0.822 | 0.838 | 0.948 | keyword −3.3, paraphrase −1.9 | 0.938 (0.894) | — | ≈ Qwen3 (same arch, not timed) | — | — | — | ≈ 100 min | CC-BY-NC-4.0 |
| USER-bge-m3 (deepvk) · GGUF Q8_0 | 0.862 | 0.852 | 0.875 | 0.960 | 0.830 | 0.838 | 0.930 | crosslingual −3.0 | 0.935 (0.890) | 349 | 24.4 | 26.9k | 8.2 / 10.9 | 325 / 551 | 53 min | Apache-2.0 |
| multilingual-e5-large-instruct · GGUF Q8_0 | 0.861 | 0.848 | 0.864 | **0.877** | 0.865 | 0.838 | 0.882 | name_script −6.4, keyword −3.3, recency −2.4, fuzzy −1.7 | 0.932 (0.865) | — | ≈ bge-m3 (same arch, not timed) | — | — | — | ≈ 53 min | MIT |
| harrier-oss-v1-0.6b · GGUF Q8_0 | 0.857 | 0.843 | 0.845 | **0.770** | 0.847 | 0.844 | 0.798 | recency −9.5, keyword −4.3 | 0.917 (0.868) | — | ≈ Qwen3 (same arch, not timed) | — | — | — | ≈ 100 min | MIT |
| snowflake-arctic-embed-l-v2.0 · GGUF Q8_0 | 0.852 | 0.842 | 0.866 | 0.951 | 0.823 | 0.833 | 0.916 | keyword −4.3, crosslingual −4.1, name_script −3.1, fuzzy −2.0, paraphrase −1.8 | 0.926 (0.895) | — | ≈ bge-m3 (same arch, not timed) | — | — | — | ≈ 53 min | Apache-2.0 |

Reranker-off lens (`--set rerank=none`). This shows the embedder's own ranking, before the
reranker reorders it.

| embedder | EN | overall | RU | paraphrase | crosslingual | EN R@20 |
|---|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.702 | 0.719 | 0.824 | 0.527 | 0.573 | 0.880 |
| jina-v5-small | **0.727** | **0.740** | 0.823 | 0.573 | 0.612 | 0.894 |
| embeddinggemma-300m | 0.714 | 0.729 | 0.821 | 0.546 | **0.621** | **0.918** |
| jina-v5-nano | 0.713 | 0.726 | 0.807 | 0.515 | 0.609 | 0.881 |
| arctic-l-v2.0 | 0.711 | 0.725 | 0.815 | 0.541 | 0.596 | 0.895 |
| multilingual-e5-large-instruct | 0.711 | 0.714 | 0.734 | 0.548 | 0.521 | 0.865 |
| Qwen3-Embedding-0.6B | 0.710 | 0.721 | 0.791 | 0.566 | 0.552 | 0.888 |
| USER-bge-m3 | 0.705 | 0.721 | 0.823 | 0.531 | 0.613 | 0.890 |
| pplx-embed-v1-0.6b | 0.705 | 0.719 | 0.807 | 0.551 | 0.575 | 0.891 |
| harrier-oss-v1-0.6b | 0.702 | 0.696 | 0.662 | 0.556 | 0.457 | 0.868 |

### How to read the numbers

- **The eval is small.** One query moves a category by 1/n.
  - n = 3 for name_script, 7 for recency, 10 for keyword, 14 for paraphrase.
  - So a single query (k12 "slides", −0.33) is the whole "keyword −3.3/−4.3" in most rows.
  - Overall moves about 1 point per query.
- **Recall@20 with the reranker off is the embedder's real job here.** The reranker reads only
  the top 30. On that lens, gemma's +3.8 is the clearest signal, and jina-small leads
  nDCG (+2.5 EN).
- **The context header matters more to Qwen3 than to anything else.**
  - Header off, Qwen3 GGUF scores EN 0.830, the same as E4b's PyTorch fp16 0.833
    (`design.md:51`). So E4b was not an fp16 artefact.
  - With the header on it reaches 0.864: paraphrase goes from −6.1 to +0.7 and recency from
    −25 to −6.5.
  - Gemma moves little: header off 0.863, on 0.866. The earlier "paraphrase −1.8"
    (`embedder-speed-quality.md:22`) becomes +0.8.
- **Harrier's Russian collapse is three cross-lingual queries.** c12 −1.00, c18 −1.00 and
  c14 −0.86 are Russian questions over English notes. 3 × about 1.0 / 15 RU queries ≈ −0.19,
  which is the whole drop from 0.960 to 0.770. This used the card's web-search instruction on
  queries. A different instruction might help. It was not tried.
- **Timing noise.** bge-m3 was timed first and last: 24.2 vs 19.6 chunks/s (19% drift; the
  prior session saw 21%, `embedder-speed-quality.md:68`).
  - The 1-minute load before each run was 2.9–6.4: bge-m3 4.87, gemma 6.41, jina-nano 4.83,
    pplx 3.59, Qwen3 2.93, USER-bge-m3 5.32, bge-m3 repeat 6.27.
  - Qwen3's two passes differed by 23 % (39.7 / 48.7 s), above that noise line. The best of
    the two is reported, as the rules say; the 2x-slower conclusion holds with either pass.
  - The live a2kay index build had finished (0 null embeddings at 21:18), and `a2kay serve`
    sat at 0.1–6 % CPU during the runs.
  - Read differences under about 20 % as noise. The 2x gaps (gemma, jina-nano, Qwen3-class)
    are well outside it. gemma 51.7 and bge-m3 24.2 reproduce the earlier session's 52.1 and
    25.0.
- **"≈" rows were not timed.** Architecture fixes compute:
  - arctic-l-v2.0 and mE5-large-instruct are XLM-RoBERTa-large like bge-m3. USER-bge-m3, the
    same architecture with a smaller vocabulary, timed at 24.4 vs 24.2.
  - harrier-0.6b and jina-v5-small are Qwen3-0.6B like Qwen3-Embedding and pplx, both timed
    at about 13.
- **Tokens per chunk.** On this mixed EN/RU text the tokenizers come out close: 321–349
  tokens per 1100-char chunk. A third-party token count on one Russian paragraph puts Qwen3's
  tokenizer at 1.3x bge-m3's (scan agent's measurement, single source). A Russian-heavier vault
  would widen the gap with the Qwen3-based models.

### How the runs were done

- **GGUF files.** Each model ran through llama-cpp-python 0.3.36 (Metal) from a2kay's own
  `.venv`, in its own process, one at a time.
  - Taken as published: bge-m3 (`ggml-org/bge-m3-Q8_0-GGUF`), embeddinggemma
    (`ggml-org/embeddinggemma-300M-GGUF`), Qwen3 (`Qwen/Qwen3-Embedding-0.6B-GGUF`), and
    jina-v5 nano and small (`jinaai/jina-embeddings-v5-text-{nano,small}-retrieval-GGUF`).
  - Converted to Q8_0 by us from the official safetensors with llama.cpp master's
    `convert_hf_to_gguf.py`: arctic-l-v2.0, mE5-large-instruct, USER-bge-m3, harrier-0.6b and
    pplx-0.6b.
  - pplx ships a custom `PPLXQwen3Model` (Qwen3 with bidirectional attention). It was
    converted as `Qwen3Model` with `is_causal: false`. The GGUF records
    `qwen3.attention.causal = false`, and a first-token probe confirms bidirectional attention
    (the first token's vector changes when a later token changes).
- **Parity.** Every self-converted GGUF and the Qwen3 GGUF were checked against PyTorch fp32 by
  cosine on 20 chunks plus 10 queries:
  - arctic: min 0.9989
  - USER-bge-m3: 0.9995
  - mE5-instruct: 0.9998
  - Qwen3: 0.9993
  - harrier: 0.9999
  - pplx: 0.9984
  - The jina GGUFs are the vendor's own and were not parity-checked (no PyTorch reference
    run).
- **Prompts and pooling** follow each model card / `config_sentence_transformers.json`:
  - arctic: CLS, `query: ` on queries only.
  - mE5-instruct: mean, `Instruct: Given a web search query, retrieve relevant passages that
    answer the query\nQuery: ` on queries.
  - USER-bge-m3: CLS, no prompt.
  - Qwen3: last token with EOS. llama.cpp and HF both append `<|endoftext|>`, which we checked.
    Queries use the eval's KB instruction (`tests/retrieval_eval/embedders.py:35`).
  - harrier: last token, the card's `web_search_query` prompt.
  - pplx: mean, no prompt.
  - gemma: mean, `task: search result | query: ` / `title: none | text: `.
  - jina-v5: last token, `Query: ` / `Document: `.
  - Documents carry no prefix except gemma and jina.
- **Scratch harness:** `scratchpad/embscan/` (`shoot.py`, `run_eval.py`, `bench.py`,
  `parity.py`, `summ2.py`, `timing.sh`, `eval/*/report.json`, `timing.log`). It is not repo
  code.

## The scan (reported by others, not measured by us)

Sources: HF model cards (each `huggingface.co/<repo>`), the MTEB results repo
(`github.com/embeddings-benchmark/results`), llama.cpp source and PRs, and papers.
- The "raw" retrieval numbers below are averages over the MTEB results repo, computed by our
  scan agent from vendor-submitted JSON. Treat them as **single-source, mostly self-reported**.
- MIR-ru = MIRACL-ru hard negatives. BelX = Belebele ru↔en. EN3 = mean of ArguAna, SCIDOCS and
  TREC-COVID. MMTEB-R = mean over the 18 MMTEB v2 retrieval tasks.
- Caveat: MIRACL is in the training data of bge-m3, USER-bge-m3 and Nemotron-3, so MIR-ru is
  not zero-shot for them.

| model | params · arch | dim / MRL | ctx | RU | license | MIR-ru | BelX | EN3 | MMTEB-R | llama.cpp | measured here? |
|---|---|---|---|---|---|---:|---:|---:|---:|---|---|
| BAAI/bge-m3 | 568M XLM-R | 1024 / no | 8192 | yes | MIT | .703 | .923 | .417 | .565 | yes | baseline |
| google/embeddinggemma-300m | 308M Gemma3 | 768 / 512–128 | 2048 | yes | Gemma Terms (gated) | .645 | .948 | .568 | .644 | yes | yes |
| jinaai/jina-embeddings-v5-text-nano | 239M EuroBERT | 768 / 32–768 | 8192 | yes | CC-BY-NC-4.0 | .665 | .943 | .553 | .641 | yes (EuroBERT, PR #19826) | yes |
| jinaai/jina-embeddings-v5-text-small | 677M Qwen3 | 1024 / 32–1024 | 32K | yes | CC-BY-NC-4.0 | .682 | .947 | .555 | .657 | yes | yes |
| perplexity-ai/pplx-embed-v1-0.6b | 0.6B Qwen3, bidirectional | 1024 | 32K | not listed explicitly | MIT | .695 | .950 | .582 | .664 | via `is_causal` (PR #20746); arch rename needed | yes |
| Qwen/Qwen3-Embedding-0.6B | 596M Qwen3 | 1024 / 32–1024 | 32K | yes | Apache-2.0 | .625 | .920 | .620 | .651 | yes, official GGUF | yes |
| microsoft/harrier-oss-v1-0.6b | 0.6B Qwen3 | 1024 | 32K | listed | MIT | .660 | .926 | .584 | .717 | yes | yes |
| deepvk/USER-bge-m3 | 359M (bge-m3, RU/EN vocab) | 1024 | 8192 | RU-focused | Apache-2.0 | .677 | .908 | .390 | .453 | yes | yes |
| Snowflake/snowflake-arctic-embed-l-v2.0 | 568M XLM-R | 1024 / 256 | 8192 | yes | Apache-2.0 | .675 | .910 | .543 | .593 | yes | yes |
| intfloat/multilingual-e5-large-instruct | 560M XLM-R | 1024 | 512 | yes | MIT | (repo rows inconsistent) | .930 | .534 | .581 | yes | yes |
| Qwen/Qwen3-Embedding-4B | 4B | 2560 | 32K | yes | Apache-2.0 | .710 | .955 | .667 | .703 | yes | no: about 7x compute |
| ibm-granite/granite-embedding-311m-multilingual-r2 | 311M ModernBERT | 768 / 512–128 | 32K | yes | Apache-2.0 | .569 | .868 | .491 | .648 | yes | earlier shootout (`embedder-speed-quality.md:23`) |
| microsoft/harrier-oss-v1-270m | 270M Gemma3 | 640 | 32K | listed | MIT card, Gemma-derived (unclear) | .609 | .879 | .557 | .669 | yes | no: weak RU, license unclear |
| ai-forever/FRIDA | 823M T5 enc. | 1536 | 512 | RU first, EN "unknown" | MIT | .724 | — | — | — | yes | no: RU-only, 512 ctx, about 2x compute |
| nvidia/Nemotron-3-Embed-1B | 1.14B Ministral3 | 2048 | 32K | yes | OpenMDW-1.1 | .721 | — | — | — | **no** (arch not supported) | no: MMTEB eval sets in its training data per card |
| Alibaba-NLP/gte-multilingual-base | 305M | 768 | 8192 | yes | Apache-2.0 | .639 | — | .447 | .581 | **no** (`NewModel`) | no |
| nomic-ai/nomic-embed-text-v2-moe | 475M MoE | 768 / 256 | 512 | yes | Apache-2.0 | .660 | .901 | .513 | .601 | yes | no: 512 ctx, weaker |
| jinaai/jina-embeddings-v3 | 572M + LoRA | 1024 | 8192 | yes | CC-BY-NC-4.0 | .654 | .917 | .470 | .567 | yes (adapters) | no: superseded by v5 |
| codefuse-ai/F2LLM-v2 0.6B / 330M | Qwen3 | 1024 | 40K | yes | Apache-2.0 | .582 / .580 | .932 / .916 | .438 / .436 | .595 / .575 | yes | no: weak RU |
| KaLM-Embedding mini-instruct v2/v2.5 | 494M Qwen2 | 896 | 32K | no RU results | Apache-2.0 | — | — | .525 / .549 | — | yes | no: no RU evidence, MTEB-train heavy |
| LiquidAI/LFM2.5-Embedding-350M | 354M | 1024 | 512 | **no RU** | LFM Open License | — | — | — | — | yes | no |
| deepvk/USER2-base/small, ru-en-RoSBERTa, F2LLM v1, Octen-0.6B, arctic-m-v2.0, granite 97m | — | — | — | — | — | ≤ .63 | — | — | — | — | no: weaker RU retrieval |

Where the benchmarks and our eval agree, and where they don't:
- **English.** Every newer model is far ahead of bge-m3 on English benchmarks (EN3 +0.14 to
  +0.20). On our eval, with a reranker on top, none of that shows. bge-m3's English
  is already enough for these fictional notes, and the reranker supplies the rest.
- **Russian.** The benchmarks say no sub-1B llama.cpp model beats bge-m3 on Russian retrieval
  (MIR-ru .61–.695 vs .703). Our eval agrees: no candidate beats RU 0.960. Two fall clearly
  below: mE5-instruct 0.877 and harrier 0.770.
- **MMTEB-R leaders do not win here.** harrier-0.6b is top of that column (.717) and the worst
  candidate on our Russian and cross-lingual queries. Its card reports training on 2B+ examples
  plus GPT-5 synthetic data, with no contamination statement
  ([Bing blog](https://blogs.bing.com/search/April-2026/Microsoft-Open-Sources-Industry-Leading-Embedding-Model)).
  Treat that number as possibly benchmark-tuned.

## Per-model notes

- **bge-m3 (keep).**
  - Ties or beats every candidate on the shipped stack.
  - MIT, 8K context, 1.1 GB RSS, 8 ms query embed.
  - It is the slow one: 53 min per full vault.
- **embeddinggemma-300m: the speed option.**
  - Same quality at 2.1x speed and about 200 MB less RSS.
  - Best first-pass recall of all candidates.
  - Risks: the Gemma Terms of Use (use restrictions; `google/embeddinggemma-300m` is gated, and
    the ggml-org GGUF is ungated but carries the same terms). The context is 2048 tokens; a2kay
    chunks are about 1100 chars, so the limit does not bind today. The model does not support
    fp16 in PyTorch, which does not matter on llama.cpp.
  - qmd's default embedder (`retrieval-beyond-qmd.md:39`).
- **jina-v5-text-nano: fastest; the license blocks it.**
  - 239M EuroBERT, 2.6x faster than bge-m3, 3.5 ms queries, 620 MB RSS.
  - Costs about 1 point EN (k12, x02, r04).
  - CC-BY-NC-4.0 ([card](https://huggingface.co/jinaai/jina-embeddings-v5-text-nano-retrieval-GGUF)).
- **jina-v5-text-small.**
  - Best embedder on its own (rerank off: EN 0.727 vs 0.702).
  - Behind the reranker it scores −0.7, at about 2x bge-m3's cost. CC-BY-NC.
- **pplx-embed-v1-0.6b.**
  - Ties bge-m3 on our eval and is MIT.
  - At Qwen3-0.6B cost: 97 min per full vault. No case for it.
  - Needs our own GGUF conversion; the only published GGUF is third-party.
- **Qwen3-Embedding-0.6B.**
  - With the header on it now ties on EN (0.864), but RU drops −1.6, recency −6.5,
    name_script −3.1 (one query), and it is 2x slower.
  - Worth it only if English came to dominate and speed did not matter.
- **USER-bge-m3.**
  - bge-m3 with a trimmed vocabulary. Same speed, half the RSS (551 MB).
  - Crosslingual −3.0, EN −0.5. Its English benchmark scores fall hard (EN3 .390).
  - The smaller memory footprint is its only gain.
- **multilingual-e5-large-instruct.**
  - Best paraphrase (+2.4), but RU 0.877 and name_script −6.4. 512-token context.
- **snowflake-arctic-embed-l-v2.0.**
  - Lower than bge-m3 everywhere that counts (crosslingual −4.1).
- **harrier-oss-v1-0.6b.**
  - Russian and cross-lingual collapse (RU 0.770, crosslingual 0.798) at 2x cost. Drop it.
- **Not run:** Nemotron-3-Embed-1B (llama.cpp cannot run it, contaminated), gte-multilingual-base
  (no llama.cpp arch), Qwen3-4B (about 7x compute), FRIDA (Russian-only, 512 context), and the
  rest of the skip rows above.

## Recommendation

1. **Keep bge-m3** under "quality first".
   - No measured candidate clears the +2 gate.
   - Every candidate loses at least one English category by more than a point.
   - The losses are mostly one query each; the eval is too small to separate models within
     about 1.5 points.
2. **To roughly halve indexing time** (53 → 25 min), switch to **embeddinggemma-300m GGUF
   Q8_0**. Quality on this eval is unchanged:
   - EN −0.1, overall −0.1, RU −0.3.
   - Paraphrase +0.8, recency −2.4 (one query).
   - Recall@20 +0.4 (rerank on) / +3.8 (rerank off).
   - The decision is the license: the Gemma Terms of Use instead of MIT.
   - Implementation is a configuration change, no shelf work. `anyembed.LlamaCppEmbedder`
     already takes `pooling="mean"`, `query_prefix` and `document_prefix` (checked with
     `inspect.signature` in the repo venv). Set those, the ggml-org repo/file, and
     `EMBED_DIM` 768. The index must be rebuilt (the model name is the state
     boundary, `src/a2kay/services/search/embed.py:14`).
3. **Do not adopt** jina-v5-nano (non-commercial) or any Qwen3-0.6B-class model (Qwen3, pplx,
   harrier, jina-small). They are 2x slower for no gain behind the reranker.
4. **Next evidence, if the switch is on the table:**
   - A larger or real-vault query set (`retrieval-beyond-qmd.md` §5.1, private set).
   - On this one, every candidate is within about 1 query of bge-m3.
   - The gemma-vs-bge-m3 recall gap with the reranker off (+3.8) is the signal most likely to
     hold up.

## Sources

Measured by us (scratch, not repo code): `scratchpad/embscan/eval/*/report.json`,
`scratchpad/embscan/timing.log`, `scratchpad/embscan/shoot.py` (candidate definitions).

Repo files:
- `openspec/changes/archive/2026-10-06-find-fuzzy-tier/design.md:31` (gate), `:51` (E4b
  Qwen3), `:71-72` (shipped GGUF, header off/on)
- `docs/research/embedder-speed-quality.md:19-23` (prior rows, header off), `:68` (timing
  drift)
- `docs/research/retrieval-beyond-qmd.md:39` (qmd's models), §5.1 (fixture plan)
- `src/a2kay/services/search/embed.py:14` (state boundary), `tests/retrieval_eval/embedders.py:35`
  (Qwen3 query instruction)

Weights and GGUFs used:
- https://huggingface.co/ggml-org/bge-m3-Q8_0-GGUF
- https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF ; terms: https://ai.google.dev/gemma/terms ; card: https://huggingface.co/google/embeddinggemma-300m
- https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF ; https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
- https://huggingface.co/jinaai/jina-embeddings-v5-text-nano-retrieval-GGUF ; https://huggingface.co/jinaai/jina-embeddings-v5-text-small-retrieval-GGUF (both CC-BY-NC-4.0 per card)
- https://huggingface.co/Snowflake/snowflake-arctic-embed-l-v2.0
- https://huggingface.co/intfloat/multilingual-e5-large-instruct
- https://huggingface.co/deepvk/USER-bge-m3
- https://huggingface.co/microsoft/harrier-oss-v1-0.6b
- https://huggingface.co/perplexity-ai/pplx-embed-v1-0.6b

Scan (reported, not measured; collected by a research sub-agent, single pass):
- MTEB results repo, raw JSON (MIR-ru / BelX / EN3 / MMTEB-R averages computed by the scan
  agent, mostly vendor-submitted): https://github.com/embeddings-benchmark/results
- llama.cpp converter and PRs: https://github.com/ggml-org/llama.cpp (EuroBERT / jina-v5
  support PR #19826; `is_causal` conversion PR #20746; PPLXQwen3Model issue #20055, closed not
  planned). llama-cpp-python 0.3.36 vendors llama.cpp commit 0c1e570 (2026-10-01), per the
  scan agent.
- Papers: jina-embeddings-v5 https://arxiv.org/abs/2602.15547 ; pplx-embed
  https://arxiv.org/abs/2602.11151 ; EmbeddingGemma https://arxiv.org/abs/2509.20354 ; F2LLM
  https://arxiv.org/abs/2510.02294
- harrier training data: https://blogs.bing.com/search/April-2026/Microsoft-Open-Sources-Industry-Leading-Embedding-Model
- Nemotron-3-Embed: https://huggingface.co/blog/nvidia/nemotron-3-embed-wins-rteb and
  https://huggingface.co/nvidia/Nemotron-3-Embed-1B-BF16 (training-data list, single source)
- encodechka (STS/classification-heavy, stale; not used for ranking):
  https://github.com/avidale/encodechka
- ruMTEB retrieval for USER-bge-m3 vs bge-m3 vs mE5-instruct: https://huggingface.co/deepvk/USER2-base
- Other cards in the scan table: https://huggingface.co/<repo id as listed>.
