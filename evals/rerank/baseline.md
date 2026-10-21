# Rerank eval — baseline (2026-10-21)

The numbers are in `baseline.json`. What they mean, and the recommendation drawn from them, are in
[docs/research/2026-10-rerank-without-torch.md](../../docs/research/2026-10-rerank-without-torch.md)
(bead `a2kay-d7za`).

- **What runs.** The retrieval eval's queries through `find`. Every reranker call is recorded
  (84 queries reach the reranker, 4,199 pairs), each candidate scores the pairs in its own venv,
  and `find` is replayed with each candidate's scores. The four bge-reranker-v2-m3 variants
  scored a subset: 36 queries (all 12 Russian ones and every third of the others, 1,812 pairs).
  The two small models scored every pair.
- **Code measured.** `main` at `f9cb874` (captured and scored); the replay reproduces the same
  numbers at `9b8d9cf`, with the retrieval eval at `evals/retrieval`.
- **Where.** The devbox: 8 shared vCPUs, CPU only, 4 threads per backend, one backend at a
  time. Its 1-minute load average ran from 7 to 55 during the runs (other sessions' suites), so
  the latency numbers are noisy. `latency_second_bench_8_calls` and `threads_bench_4_calls` are
  short runs taken while the box was quieter. The quality numbers are deterministic.
- **Models.** `BAAI/bge-reranker-v2-m3@953dc6f6`, `gpustack/bge-reranker-v2-m3-GGUF@3093af03`,
  `onnx-community/bge-reranker-v2-m3-ONNX@6f5ff652`, `jinaai/jina-reranker-v1-turbo-en@b8c14f4e`,
  `Xenova/bge-reranker-base@280bcc27`, all pulled into a throwaway `HF_HOME`.
