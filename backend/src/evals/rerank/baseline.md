# Rerank eval — baseline (2026-10-21)

The numbers are in `baseline.json`. What they mean, and the recommendation drawn from them, are in
[docs/research/2026-10-rerank-without-torch.md](../../docs/research/2026-10-rerank-without-torch.md)
(bead `a2kay-d7za`).

- **What runs.** The retrieval eval's queries through `find`. Every reranker call is recorded
  (84 queries reach the reranker, 4,199 pairs), each candidate scores the pairs in its own venv,
  and `find` is replayed with each candidate's scores. The six bge-reranker-v2-m3 variants
  scored a subset: 36 queries (all 12 Russian ones and every third of the others, 1,812 pairs).
  The two small models scored every pair.
- **Code measured.** `main` at `f9cb874` (captured and scored); the replay reproduces the same
  numbers at `9b8d9cf`, with the retrieval eval at `src/evals/retrieval`.
- **Where.** The devbox: 8 shared vCPUs, CPU only, 4 threads per backend, one backend at a
  time. Its 1-minute load average ran from 7 to 55 during the runs (other sessions' suites), so
  the latency numbers are noisy. `latency_second_bench_8_calls` and `threads_bench_4_calls` are
  short runs taken while the box was quieter. The quality numbers are deterministic.
- **Follow-up run (same day, `main` at `16f1515`).** The fp32 and uint8 ONNX exports
  (`onnx-m3-fp32`, `onnx-m3-uint8`), scored on the same 1,812 pairs and replayed with the rows
  above. `latency_third_bench_8_calls_rounds_1_2` is a second short run of torch and the three
  ONNX exports, back to back. `max_abs_score_diff_vs_torch` is the largest per-pair difference
  from torch's score.
- **Venv.** The capture and every replay ran with any-markdown 0.3.0. `uv.lock` pins 0.3.1, and
  under it 16 of the 36 queries draw passages the capture never recorded: a replay in a venv
  synced to the lock reads them as 0.5, and every row drops (torch to 0.864). Replay with 0.3.0,
  or capture and score again.
- **Models.** `BAAI/bge-reranker-v2-m3@953dc6f6`, `gpustack/bge-reranker-v2-m3-GGUF@3093af03`,
  `onnx-community/bge-reranker-v2-m3-ONNX@6f5ff652` (`onnx/model_int8.onnx`, `onnx/model_uint8.onnx`, `onnx/model.onnx` + `onnx/model.onnx_data`), `jinaai/jina-reranker-v1-turbo-en@b8c14f4e`,
  `Xenova/bge-reranker-base@280bcc27`, all pulled into a throwaway `HF_HOME`.
