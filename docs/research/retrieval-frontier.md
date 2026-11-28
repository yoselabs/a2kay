# Retrieval frontier: better than qmd, cheaper to index

Status: research, 2026-10-06. Nothing here is built. It does not repeat
`retrieval-beyond-qmd.md` (pipeline, rerankers, HyDE, GraphRAG/HippoRAG, propositions) or
`embedder-speed-quality.md` (bge-m3 vs embeddinggemma vs granite, GGUF vs torch). Two parallel
notes cover standard chunking methods and the embedding-model scan; this one stays off both.

Read for this: the two notes above; `src/a2kay/services/search/{chunk,embed,index}.py`;
`tests/retrieval_eval/` (378 entities, 773 chunks, 108 queries); the ladder reports under the
session scratchpad (`ladder/FINAL*`, `embshoot/eval/*`); the live index
`~/.config/a2kay/default/search.sqlite`, opened read-only while the bge-m3 build was running
(74.7k of 124.3k chunks embedded at measurement time). No model was loaded and nothing was timed on
the GPU. Measurement scripts: `scratchpad/frontier/{census,overlap,quant}.py`.

Verdict in one screen:

- **Where the index cost actually sits.** Artifacts (projected attachments) are 68 % of characters
  (60.8M of 89.1M) and 67 % of chunks (83.1k of 124.3k), and 96 % of their letters are Latin. They are
  the only lever big enough to halve indexing time. Duplication is not one: exact duplicate chunk
  bodies are 2.1 % of characters, near-duplicates 0.6 %, repeated template lines 0.3 %, and the embed
  cache already skips identical embed texts.
- **Top 3, all untested on our eval:**
  1. **Tiered dense for artifacts**: embed only one vector per artifact *section head*; keep the full
     artifact text lexical-only (BM25 + RU stems), with the multilingual reranker picking the passage.
     About 55 % of today's embedded characters and 72 % of its vectors, so roughly 27–55 min instead of 48–77 min.
  2. **bge-m3's own sparse head, from the same forward pass**: per-token weights from a 3.5 kB linear
     layer on the hidden states llama.cpp already computes. On long documents the bge-m3 paper reports
     sparse at 62.2 nDCG@10 against 52.5 for dense and 53.6 for BM25 (MLDR). It is the right
     lexical leg for artifacts, and it is close to free at index time.
  3. **Contextual chunk embeddings** (`pplx-embed-context-v1-0.6b`, MIT, 2026): the chunk vector
     sees the whole document, which replaces the template header and the 150-char overlap. It sets a
     new state of the art on ConTEB, but it needs torch with `trust_remote_code` and has no GGUF.
- **Measured negatives:** Matryoshka truncation of bge-m3 loses 11–16 % of the top-10 neighbours at
  512-d (bge-m3 is not MRL-trained). Binary vectors without a float or int8 copy lose 15–30 % (Hamming only: 19–30 %; float query against ±1 docs: 15–22 %). **int8 keeps 97.5 % at a
  quarter of the size**, so int8 storage is a do-regardless change, not a frontier idea. doc2query
  costs hours of generation on 124k chunks, more than embedding the whole vault.
- **The eval cannot decide spikes 1–2 as it stands:** it has **zero artifact anchors**. Spikes 1
  and 2 need a new artifact class first (§3.0).

---

## 1. What the 89M characters are (measured, CPU only)

| measure | value | note |
|---|---:|---|
| chunks / chars | 124,285 / 89,148,077 | 7,431 entities and files; 3,222 artifact files |
| artifact share | 83,135 chunks (67 %), 60.8M chars (68 %) | median 876 chars per chunk; 48,091 distinct artifact sections |
| non-artifact | 41,150 chunks, 28.4M chars | calls 14.9M, signals 5.0M, research 2.8M |
| Cyrillic share of letters | 3.9 % artifacts · 21.8 % rest · 9.9 % all | RU-majority chunks: 3.2 % artifacts, 14.6 % rest |
| size skew | top 10 files 6.9 % of chars, top 100 18.6 %, top 500 40.2 % | 57 artifacts hold more than 100 chunks each (14.3k chunks) |
| exact-duplicate chunk bodies (whitespace and case folded) | 5,087 chunks (4.1 %), 1.9M chars (2.1 %) | 76 % of them in artifacts; 124 files fall in 38 identical-file groups |
| …once the context header is included (what is embedded) | 659 (0.5 %) | the embed cache (`embedding_cache`, keyed by text hash) already dedupes these |
| near-duplicates (MinHash on 5-word shingles, Jaccard ≥ 0.8, beyond exact) | 733 chunks (0.6 %), 0.55M chars | mostly artifacts and claims |
| template lines (≥ 15 chars, in ≥ 20 files) | 156 distinct, 0.29M chars (0.3 %) | table rules, "## Action items", a transcript timezone notice |
| window overlap (150 of 1,100 chars, long sections) | ~7.0M chars (7.8 %) | for the chunking note; late chunking (§2.7) removes the need for it |
| low-letter chunks (< 45 % letters: tables, numbers, logs) | 4,661 (3.8 %), 4.3 % of chars | candidates for lexical-only |
| short chunks (< 120 chars) | 15,703 (12.6 %) | identity and inline-item chunks, by design |

Conclusions:

- **Dedupe is refuted as a cost lever.** Body dedupe across headers could save up to about 4 % of
  chunks. Doing it means sharing one vector across different context headers, which throws away the
  header's benefit. Near-duplicates and template lines add about 1 %.
- **Artifacts are the lever.** Artifact text is long, almost entirely English, and stored in big
  files. That is exactly the setting where the bge-m3 paper finds lexical and sparse retrieval
  matching or beating dense (§2.3).
- `pending()` already embeds artifacts last (the `search_chunks_pending` index orders by kind:
  entities, then calls, then artifacts). The index is therefore usable before the artifacts finish
  embedding, so a lazy artifact tier is half built.
- There is no query log to tier by (the audit log redacts `text`, and agent `find` calls are rare in
  it). Tiering by observed access is not possible yet; tiering by kind is.

## 2. Ranked ideas

Gain = expected nDCG@10 effect on our eval, or on a recall proxy where stated. Index cost is
relative to today's full bge-m3 build (48–77 min, `embedder-speed-quality.md`). Storage is relative
to today's float32 vectors: 124k × 4 KB = 509 MB in `search.sqlite`, plus 326 MB of embed cache.

| # | idea | gain (expected) | index cost | storage | effort | verdict | source |
|---|---|---|---|---|---|---|---|
| 1 | **Tiered dense: artifacts get section-head vectors only; full artifact text lexical (+ sparse, #2)** | 0 to −1 overall if the cross-lingual chain holds (§3.1); a loss on paraphrase questions into artifact bodies | **−45 % chars** (49.4M of 89.1M embedded; 89k of 124k vectors) | −28 % vectors | M (index.py flag, new eval class) | **untested — spike 1** | census §1; MLDR (bge-m3 paper Table 3); LongRAG (bigger units) |
| 1b | Card variant: one vector per artifact (title, parent, first 1,100 chars) | larger recall risk inside long artifacts | **−64 %** (31.9M chars, 44k vectors) | −64 % | S | untested — arm of spike 1 | as #1 |
| 2 | **bge-m3 sparse head (lexical weights) from the existing pass, via llama.cpp `pooling=NONE`** | +0–1 on the entity eval (the reranker absorbs most of it); more on long-doc and keyword questions (MLDR: sparse +9.7 over dense, dense+sparse +12.3) | ~0 extra forward passes (to be verified); only the cost of reading back per-token outputs | +~100–250 MB inverted table `(token_id, cid, weight)`, pruned | M | **untested — spike 2** | bge-m3 paper §3.2, Tables 1, 3; repo file list (sparse_linear.pt, 3.52 kB) |
| 3 | **Contextual chunk embeddings: pplx-embed-context-v1-0.6b** | ConTEB +~1 over a ModernBERT-Large baseline (paper's own numbers); our gain unknown, and it competes with the template header | ~−5–15 % tokens (no header, no overlap), but a torch runtime is ~1–2× slower than GGUF (unmeasured) | same dims; native int8 = ¼ | L (torch, remote code, per-document encode) | **untested — spike 3** | pplx paper arXiv 2602.11151 (single source); model card |
| 4 | **int8 vector storage** (rescoring optional) | −0 (97.5 % of the float top-10 neighbours kept, measured) | 0 | **−75 %** (127 MB) | S | **supported (measured)**; do regardless | §2.2; HF quantization blog |
| 5 | Entity-card vector: title + aliases + field values + titles of linked entities, one per entity (an extension of today's identity chunk) | +? on multihop and fuzzy_decision; qmd cannot build it (no typed links) | +7.4k vectors (+6 %) | +6 % | S | untested — small spike (§3.4) | HippoRAG 2 and LongRAG as support, not origin |
| 6 | Caller-written phrasings (already supported: `find` takes a list) | **+0.4 EN, +2.3 paraphrase, measured**; p95 +376 ms | 0 | 0 | 0 (tool description) | **supported (ladder FINAL vs FINAL-phr)** | ladder reports |
| 7 | Binary vectors + float/int8 rescoring of the top 200 | −0 (99.4–99.8 % of the top-10, measured) | 0 | needs float or int8 kept beside it, so binary adds 16 MB | S | supported but **pointless at 124k**: a float in-memory scan already takes 12 ms | §2.2 |
| 8 | Matryoshka truncation of bge-m3 (512 / 256-d) | **−11 to −26 % of the top-10 neighbours** | 0 | −50 / −75 % | S | **refuted (measured)**: bge-m3 is not MRL-trained | §2.2 |
| 9 | Late interaction (bge-m3 multi-vector, jina-colbert-v2, answerai-colbert-small) + token pooling / MUVERA | MIRACL +1.3 over dense for bge-m3 multi-vector; MLDR +5.1 | ~0 extra encode (same pass) | **~57 GB** at 1024-d fp16 for ~28M tokens; ~1.2 GB at 128-d 2-bit after pooling | L | skip: storage; licenses (jina NC, answerai EN-only); the reranker already covers it | bge-m3 paper; token pooling 2409.14683; MUVERA 2405.19504; model cards |
| 9b | Just-in-time dense: embed lexically retrieved, not-yet-embedded chunks at query time | ~0: it embeds only what BM25 already found, so it adds no recall on vocabulary mismatch, and the reranker reads those texts without a vector | moves cost to query time (~1.6 s per 40 chunks at 25 chunks/s) | 0 | S | **skip as a query-time step**; the useful form is the background order `pending()` already runs (artifacts last) | reasoning from §2.1; `embedder-speed-quality.md` throughput |
| 10 | Dedupe near-duplicates and template lines before embedding | ≤ 1 % of chars after the embed cache | −1 % | −1 % | S | **refuted (measured)** | §1 |
| 11 | doc2query / Doc2Query-- (generate questions per chunk at index time) | +up to 16 % on MS MARCO BM25 | **hours**: 124k × ~5 × ~15 tokens ≈ 9M generated tokens | +lexical | M | **refuted on cost** | Doc2Query-- 2301.03266 |
| 12 | Corpus-conditioned embeddings (cde) | gains largest out of domain and on small corpora | two passes (corpus sample, then documents) | same | L | skip: English, research code, superseded by #3 for our case | cde 2410.02525 |
| 13 | opensearch inference-free multilingual sparse (separate doc encoder) | MIRACL-ru 0.658 vs BM25 0.256 | a second 160M encoder pass over all chunks (+~30 % time, estimate) | +inverted table | M | skip unless #2 fails parity: #2 gives a sparse leg without a second model | model card; Geng et al. 2411.04403 |
| 14 | Learned sparse, English SPLADE-v3 | BEIR +2 % over SPLADE++ | a second encoder pass | +inverted table | M | skip: English-only, CC-BY-NC-SA | SPLADE-v3 2403.06789 |
| 15 | Reasoning-intensive retrieval (BRIGHT-style models, reasoning rerankers) | large on BRIGHT, flat on BEIR | 7B-class | — | L | skip (covered in `retrieval-beyond-qmd.md`); the caller reasons | prior note |

### 2.1 Why #1 can hold quality: who answers which question

Dense vectors earn their cost where the question and the text share no words: paraphrase, and
RU→EN. For an artifact chunk, a vector does only one job: getting the artifact into the candidate
set. The reranker (bge-reranker-v2-m3, multilingual) then reads the text itself and needs no vector.
The tiered chain has to cover that job like this:

```
RU or EN question
  ├─ dense over entity chunks (as today)               → entity candidates
  ├─ dense over artifact section heads (1 per section)  → artifact section candidates   ← keeps RU→EN and paraphrase routing
  ├─ BM25 + RU stems (+ bge-m3 sparse, #2) over all artifact text → passage candidates   ← needles and exact terms
  └─ graph leg (as today)
fuse → for each artifact section candidate, pull its best passages lexically (question terms + sparse)
     → bge-reranker-v2-m3 over the top 30–40 passages (multilingual: scores RU question × EN passage)
```

- What is lost: a paraphrased or cross-lingual question whose answer is deep in a long section, where
  neither the section head (heading path plus its first 600 chars) nor the question's words reach it.
  Spike 1 measures exactly this class.
- Support for the direction (not proof): on long documents, BM25 (53.6) is level with bge-m3 dense
  (52.5), and sparse is above both (62.2) (bge-m3 paper, MLDR, nDCG@10). The caveat is that MLDR
  ranks whole documents up to 8,192 tokens, while we rank about 1,100-char chunks. LongRAG argues for
  bigger retrieval units with fewer candidates (22M → 600K units, Wikipedia, single source).
- Cost arithmetic (census): non-artifact chunks are 28.4M chars. 48,091 artifact section heads at up
  to 600 chars are 21.0M chars, so 49.4M chars and 89.2k vectors. At chars/s that is 55 % of today; at
  chunks/s, 72 %. Expect 27–55 min instead of 48–77 min. The card variant (#1b) is 31.9M chars and
  44k vectors, about 36 %, or 17–28 min.

### 2.2 Storage and search: measured on the live vectors

`quant.py`: 74,720 shipped bge-m3 vectors (GGUF Q8_0, float32 blobs). The 300 query proxies were
either short chunks (< 160 chars: identity and inline items, which are query-like) or ordinary
chunks. The figure is **neighbour-set recall against the float top-10, not nDCG**, and the
ordinary-chunk proxy is easier than real questions.

| representation | bytes/vector | short-chunk proxy | chunk proxy |
|---|---:|---:|---:|
| float32 (today) | 4,096 | 1.000 | 1.000 |
| int8, per-dimension calibrated | 1,024 | **0.975** | **0.976** |
| truncate to 768 / 512 / 256 (renormalized) | 3,072 / 2,048 / 1,024 | 0.933 / 0.892 / 0.824 | 0.905 / 0.841 / 0.740 |
| binary, Hamming only | 128 | 0.808 | 0.701 |
| binary top-200 → float rescore | 128 + float kept | 0.998 | 0.994 |
| binary top-200 → float query · ±1 doc (no float kept) | 128 | 0.853 | 0.783 |

- The published reference is HF's quantization study: binary keeps about 92.5 % of retrieval
  performance without rescoring and about 96 % with it; int8 keeps 97–99 %. Those were models other
  than bge-m3, measured on MTEB retrieval.
- **Binary-only storage fails here.** Rescoring needs int8 or float vectors kept somewhere, so binary
  saves nothing on disk at our scale.
- **Search latency is a scan-format question, not a quantization one.** A numpy float32 scan over
  74.7k × 1024 took 12 ms per query on CPU (about 20 ms projected at 124k). The prior note estimated
  ~180 ms for sqlite-vec's scalar scan at 40k × 1024. The win is keeping an in-RAM matrix
  (`retrieval-beyond-qmd.md` D7). float16 matmul in numpy on this CPU was 26× slower (314 ms); use
  float32 or int8 in RAM, not float16.
- Matryoshka: bge-m3 was not trained for truncation, and it shows (0.84–0.89 at 512-d). This
  refutes truncation for the shipped model. A model with MRL training (Qwen3-Embedding, granite r2,
  embeddinggemma) is the embedding note's question.

### 2.3 Learned sparse: what the prior note missed

The prior note judged learned sparse "no gain over a good dense leg", citing MIRACL-ru
(dense+sparse 69.8 vs dense 70.1). That holds for passage-level Russian Wikipedia. The same paper's
long-document table points the other way, and long documents are what our artifacts are:

| bge-m3 mode | MIRACL avg (passages, 18 langs) | MIRACL ru | MLDR avg (long docs, ≤ 8,192 tok) | MLDR ru | MLDR en |
|---|---:|---:|---:|---:|---:|
| BM25 | 31.9 | 25.6 | 53.6 | 61.3 | 57.0 |
| Dense | 69.2 | 70.1 | 52.5 | 59.5 | 48.9 |
| Sparse | 53.9 | 44.5 | **62.2** | **72.9** | **62.1** |
| Multi-vec | 70.5 | 71.2 | 57.6 | 64.2 | 55.8 |
| Dense+Sparse | 70.4 | 69.8 | **64.8** | 75.6 | 64.2 |
| All (w = 1, 0.3, 1) | 71.5 | 71.7 | 65.0 | 73.8 | 63.8 |

(nDCG@10. Source: bge-m3 paper, Tables 1 and 3.)

- The sparse weight is `relu(W_lex · H[i])` per token, with W_lex ∈ R^{1024×1}, over the
  **last-layer hidden states**. A term that repeats keeps its maximum weight. The score is
  Σ over shared terms of w_q · w_p (paper §3.2). The released head is `sparse_linear.pt`, 3.52 kB.
  The multi-vector head is `colbert_linear.pt`, 2.1 MB (bge-m3 repo file list).
- **Why it is nearly free for us.** bge-m3's dense vector is the CLS token's hidden state. With
  `pooling=NONE`, llama.cpp returns every token's hidden state from the same decode, and
  llama-cpp-python 0.3.36 (installed) exposes `LLAMA_POOLING_TYPE_NONE`; `anyembed.LlamaCppEmbedder`
  already takes a pooling argument. One pass then yields dense (token 0, normalized), sparse (a
  1024-wide dot product per token) and, if ever wanted, multi-vector.
  **Unverified:** that the GGUF per-token output equals the HF `last_hidden_state` the head was
  trained on, i.e. raw and not normalized. Spike 2, step 0 checks this.
- Storage: after pruning to the top ~64 weights per chunk, 124k × 64 × ~6 B ≈ 48 MB raw, about
  100–250 MB as a SQLite table `(token_id, cid, weight)` with an index (estimate). FTS5's bm25 cannot
  score external weights, so the sparse score is a `GROUP BY cid` sum over the query's 5–30 token ids.
- RU caveat: on passage-level Russian, sparse alone (44.5) is far below dense (70.1). Sparse is the
  artifact and keyword leg, never a replacement for dense on RU entities.
- LIMIT (Weller et al., ICLR 2026) is a supporting argument for keeping a strong lexical leg.
  Single-vector embedders reach ≤ 18.9 recall@100 on its combinatorial queries, against 93.6 for
  BM25. The dataset is adversarial to single vectors by construction.

### 2.4 Late interaction, made cheap: still too big

- ~28M bge-m3 tokens (89.1M chars ÷ 3.18 chars/token, from 346 tokens per 1,100 chars in
  `embedder-speed-quality.md`). bge-m3 multi-vector at 1024-d fp16 needs about 57 GB.
- Making it cheaper: token pooling halves the vector count with "virtually no" loss, and cuts 66–75 %
  with < 5 % loss on most datasets (Clavié et al. 2024). MUVERA turns multi-vector search into
  single-vector MIPS: +10 % recall and −90 % latency against PLAID on BEIR. Even with pooling and
  128-d 2-bit residuals, the index lands around 1 GB, plus a second retrieval engine.
- Licensable small models: answerai-colbert-small-v1 (33M, 96-d, Apache-2.0, BEIR 53.79) is
  English-only. jina-colbert-v2 (0.6B, 128/96/64-d, MIRACL-ru 0.643) is CC-BY-NC-4.0.
- Verdict: skip. Its benefit (+1.3 MIRACL, +5.1 MLDR over dense) overlaps with the cross-encoder we
  already run on the top 30, and with #2.

### 2.5 Structure qmd cannot have

- **Graph leg and HippoRAG-style PPR**: already shipped (ladder `graph: 1.0`). Not repeated.
- **Entity card (#5)**: one vector per entity built from structured data qmd has no access to:
  title, aliases, kind, salient field values (status, decision outcome, owner), and the titles of
  linked entities with their edge names. 7.4k vectors, about +6 % index time. It targets "which
  decision was about X" and multihop questions, where a chunk-level hit lands on the wrong child. It
  extends today's identity chunk (title + aliases). Untested.
- **Small-to-big by containment**: the match unit is a chunk or section head; the return unit is the
  section or the parent entity. That is spike 1's mechanism applied to artifacts.
- RAPTOR / GraphRAG summaries: skip (LLM cost; prior note).

### 2.6 Query-side tricks instead of index cost

- **Caller phrasings, measured** (`ladder/FINAL` vs `FINAL-phr`): EN nDCG@10 0.854 → 0.858,
  paraphrase 0.843 → 0.866, R@20 0.910 → 0.924, nothing down; p95 1,043 → 1,419 ms. Zero index cost.
  The cheapest quality gain available is a tool description that asks the agent for 2–3 phrasings,
  one of them in the other language.
- doc2query: the expansion is generated at index time. 124k chunks × ~5 questions × ~15 tokens ≈ 9M
  generated tokens. Even a small local generator at a few thousand tokens/s takes hours (estimate),
  more than the 48–77 min to embed everything. Doc2Query-- filters after generation (+16 %
  effectiveness, −33 % index size on MS MARCO), so the generation cost stays. Refuted on cost.
- HyDE and server-side expansion: covered and rejected in the prior note (the caller writes `hyde`).

### 2.7 New in 2025–2026

- **Contextual chunk embeddings.** `pplx-embed-context-v1` (Perplexity, Feb 2026, MIT, 0.6B / 4B,
  1024 / 2560-d) encodes a document's chunks together, as `chunk1 [SEP] chunk2 …` up to 32K tokens
  (late chunking, trained for it). It outputs int8 natively. ConTEB average nDCG@10: 0.6B 76.53,
  4B 81.96, voyage-context-3 79.45, ModernBERT-Large baseline 75.6, Anthropic contextual 72.4.
  MIRACL (their Table 2, MTEB's MIRACLRetrievalHardNegatives, so not comparable with the bge-m3
  paper's MIRACL dev figures), avg / ru: pplx-0.6B int8 68.6 / 69.5; Qwen3-Embedding-0.6B
  61.2 / 61.0; pplx-4B int8 66.2 / 68.2; Qwen3-Embedding-4B 69.5 / 71.7. The 0.6B beats its own 4B
  there, which is odd and unexplained. Binary costs the 0.6B 2–4.4 points (ru 69.5 → 64.1).
  **All figures come from the authors' own paper (single source).**
  Blockers: `trust_remote_code` with torch or ONNX, and no GGUF; a2kay just moved embedding off torch.
  A 1 MB artifact exceeds 32K tokens, so it needs windowing.
  voyage-context-3 is API-only: skip (ADR 0042, local only).
- ConTEB / InSeNT (2505.24782) is the benchmark behind this line of work: chunks whose meaning
  depends on the document around them. Our template header is a cheap approximation of the same
  thing.
- LIMIT (above) is the theoretical argument against single-vector-only retrieval: keep BM25 and
  sparse legs.
- Inference-free sparse retrievers got close to inference-based ones (Geng et al. 2024: +3.3 BEIR
  over the previous inference-free best, 1.1× BM25 latency). This only matters if #2 fails.

## 3. Spike designs (top 3)

### 3.0 Shared prerequisites

- **Eval gap: `tests/retrieval_eval` has no artifacts** (`grep -c "type: artifact" anchors.yml` → 0).
  Spikes 1 and 2 need a new class before they mean anything:
  - add ~20 fictional artifact anchors, each a long EN text (10–60k chars: a call transcript, a
    vendor PDF projection, a spec), attached under existing anchors (a project, a research), plus
    3 near-duplicate decoys (the same transcript re-exported, which census found 38 real groups of);
  - add ~24 queries in class `artifact`: 8 EN keyword or needle (a figure or name deep inside), 8 EN
    paraphrase (no shared words), 8 RU→EN cross-lingual. Grades as in `queries.yml`, with the
    artifact as 3 and its parent as 1;
  - the same rule as the rest of the eval: fictional names only, committed once.
  With 24 queries one query moves the class by about 4 points. Read class results as directional, and
  keep the RU→EN slice (8 queries) as a veto, not a score.
- **Gate (from the prior note):** overall nDCG@10 not down more than 1 point, no category down more
  than 1 point, and the artifact class not down more than 2 points (it is new and small).
- **Cost** cannot be measured on 773 chunks. Project it from the live index: embedded chars and
  vector counts from `census.py` and `overlap.py`, times the chars/s measured in
  `embedder-speed-quality.md`.
- **Vehicle:** a spike worktree. `embshoot/run_eval.py` swaps only the embedder, so spikes 1 and 2
  need index.py changes behind a `fuzzy.SETTINGS` flag (the way `ctx_prefix` is done), summarized
  with `ladder.py`.
- **GPU gate:** first check
  `sqlite3 -readonly ~/.config/a2kay/default/search.sqlite "select sum(emb is null) from search_chunks"`
  = 0, and keep runs out of the live build's way.

### 3.1 Spike 1: tiered dense for artifacts

- **Arms** (one flag, `artifact_dense`):
  - `all`: today, every artifact chunk embedded;
  - `heads`: one vector per artifact section: `header · heading path · first 600 chars`. The other
    artifact chunks keep `emb = NULL` and stay in FTS;
  - `card`: one vector per artifact: title, parent title, first 1,100 chars;
  - `none`: artifacts lexical-only (the floor).
- **Retrieval change** for `heads` and `card`: a dense hit on a head or card expands to that
  section's or artifact's chunks. They are ranked lexically against the question (BM25 + RU stems),
  and the best 2 go into the rerank pool. This is the chain in §2.1.
- **Decides it:** artifact-class nDCG@10 for `heads` within 2 points of `all`, and the RU→EN artifact
  slice not below `all` by more than 1 query, with every other category unchanged (it must be:
  entity chunks do not change). If `heads` passes and `card` also passes, take `card` (−64 % instead
  of −45 %).
- **Cost readout:** embedded chars and vectors per arm from the live census: `all` 89.1M / 124k,
  `heads` 49.4M / 89k, `card` 31.9M / 44k. Then minutes at the measured bge-m3 GGUF 27.5k chars/s.
- Effort: ~1 day (flag in `pending()` and the chunk-row builder, head expansion in the query, the
  eval class).

### 3.2 Spike 2: bge-m3 sparse head from the same pass

- **Step 0, parity (CPU is enough, no timing).** Download `sparse_linear.pt` (3.52 kB) and
  `colbert_linear.pt` (2.1 MB) from `BAAI/bge-m3`; the local HF cache has the model weights but not
  these heads, so this needs the owner's OK. Then, on 20 eval chunks, compare:
  (a) HF `XLMRobertaModel` `last_hidden_state` from the cached `pytorch_model.bin`, head applied in
  torch, the FlagEmbedding recipe;
  (b) llama-cpp-python `pooling_type=LLAMA_POOLING_TYPE_NONE` on `bge-m3-q8_0.gguf`, the same head in
  numpy.
  Pass when token-0 cosine ≥ 0.999 against today's CLS vector, per-token cosine ≥ 0.995, and the top-20
  sparse terms per chunk have Jaccard ≥ 0.9. If it fails, the GGUF output is normalized or truncated.
  Stop, and fall back to idea #13 (opensearch multilingual) as a separate encoder.
- **Step 1, the leg.** Store `(token_id, cid, weight)`, top 64 per chunk. Query side: the same pass
  over the question (~8 ms today). Score = Σ w_q·w_p. Three arms:
  - `+sparse`: a new RRF leg beside BM25, weight 0.3 relative to dense (the paper's w2);
  - `sparse-for-artifacts`: the sparse leg only over artifact chunks, combined with spike 1's `heads`;
  - `replace-bm25`: sparse instead of the BM25 rank leg. FTS stays for `find`'s exact tier, which
    never changes.
- **Decides it:** keyword, paraphrase and artifact-class nDCG@10 up with nothing down more than
  1 point. `exact_id` and `exact_phrase` must not move: they never go through this leg. The
  index-time readout is chunks/s with `pooling=NONE` vs `cls` on the `embspeed` set (pass: within
  5 %), plus the table size in MB on the eval, projected to 124k.
- Expected: little on the entity eval, where the reranker already fixes lexical misses; the real test
  is the artifact class. If `sparse-for-artifacts` + `heads` matches `all` on artifacts, spikes 1 and
  2 together are the cheaper-and-not-worse index.

### 3.3 Spike 3: contextual chunk embeddings (pplx-embed-context-v1-0.6b)

- **Arm:** a new `shoot.make` key, torch on MPS with `trust_remote_code`, int8 output compared by
  cosine (model card). The embed call takes a document's chunks as one list. The harness change:
  group pending chunks by `file` and call once per document, windowing documents over ~24K tokens.
  The template header is off for this arm, since the model supplies context. A second sub-arm puts
  the header back on.
- **Compared against:** bge-m3 GGUF with `ctx_prefix` on (shipped), on the full eval and on the
  artifact class from §3.0. Artifacts are where document context should matter most.
- **Decides it:** overall nDCG@10 ≥ +2 points (the prior note's adoption gate for a model change),
  with crosslingual and RU not down. Speed: chars/s on the `embspeed` 512-chunk set. A pass needs
  speed ≥ bge-m3 GGUF's 27.5k chars/s, or a quality gain large enough that the owner accepts slower
  indexing.
- Kill early if the RU slice drops more than 1 query. The paper's RU numbers are mixed: the 0.6B
  is ahead of Qwen3-0.6B, the 4B behind Qwen3-4B.
- Effort: ~1 day (a torch/ONNX runtime outside `anyembed`; per-document batching).

### 3.4 Small extra: entity cards

One vector per entity from the graph (title, aliases, kind, top fields, linked titles with edge
names), added as one more dense leg. It decides on multihop and fuzzy_decision nDCG@10 (eval n = 8
and 11), with the usual no-category-down gate. It costs +7.4k vectors. It can run on today's eval
with no new anchors.

## Sources

Papers
- BGE M3-Embedding (Chen et al., 2024), Tables 1–3, §3.2: https://arxiv.org/abs/2402.03216
- On the Theoretical Limitations of Embedding-Based Retrieval / LIMIT (Weller et al., 2025, ICLR 2026): https://arxiv.org/abs/2508.21038 ; Table 5: https://arxiv.org/html/2508.21038
- Diffusion-Pretrained Dense and Contextual Embeddings / pplx-embed (Eslami et al., Feb 2026): https://arxiv.org/abs/2602.11151 ; tables: https://arxiv.org/html/2602.11151
- ConTEB / InSeNT, context outside the chunk: https://arxiv.org/abs/2505.24782
- Late Chunking: https://arxiv.org/abs/2409.04701
- Reducing the Footprint of Multi-Vector Retrieval via Token Pooling (Clavié, Chaffin, Adams, 2024): https://arxiv.org/abs/2409.14683
- MUVERA (Dhulipala et al., 2024): https://arxiv.org/abs/2405.19504
- SPLADE-v3 (Lassance et al., 2024): https://arxiv.org/abs/2403.06789
- Inference-free learned sparse retrievers (Geng et al., 2024): https://arxiv.org/abs/2411.04403
- Doc2Query-- (Gospodinov, MacAvaney, Macdonald, 2023): https://arxiv.org/abs/2301.03266
- Contextual Document Embeddings, cde (Morris, Rush, 2024): https://arxiv.org/abs/2410.02525
- LongRAG (Jiang, Ma, Chen, 2024): https://arxiv.org/abs/2406.15319
- HippoRAG 2: https://arxiv.org/abs/2502.14802

Models, repos, posts
- bge-m3 repo files (sparse_linear.pt 3.52 kB, colbert_linear.pt 2.1 MB): https://huggingface.co/BAAI/bge-m3/tree/main
- pplx-embed-context-v1-0.6b card (MIT, late chunking, int8, trust_remote_code, ONNX): https://huggingface.co/perplexity-ai/pplx-embed-context-v1-0.6b
- Embedding quantization (HF, 2024): https://huggingface.co/blog/embedding-quantization
- opensearch-neural-sparse-encoding-multilingual-v1: https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-multilingual-v1
- answerai-colbert-small-v1: https://huggingface.co/answerdotai/answerai-colbert-small-v1
- jina-colbert-v2: https://huggingface.co/jinaai/jina-colbert-v2
- llama-cpp-python (pooling types): https://github.com/abetlen/llama-cpp-python

Local evidence (session scratchpad, not committed)
- `frontier/census.py`, `frontier/overlap.py`: §1. `frontier/quant.py`: §2.2.
- `ladder/FINAL`, `ladder/FINAL-phr`: §2.6. `embedder-speed-quality.md`: throughput and token figures.
