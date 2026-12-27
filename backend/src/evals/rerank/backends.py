"""Three ways to run the same cross-encoder recipe: P(relevant) of each (question, passage) pair.

Each backend reproduces today's ``rerank.LocalReranker`` recipe — a plain pair, the passage
truncated (never the question), batches of 16, sigmoid of the one logit — so a difference in
the scores is the runtime's and the weights' format, nothing else.

- :class:`Torch` — transformers fp32, today's path (the baseline).
- :class:`Onnx` — onnxruntime + tokenizers (no torch, no transformers).
- :class:`Gguf` — llama-cpp-python with rank pooling (``LLAMA_POOLING_TYPE_RANK``).

Each one runs in its own venv (see ``__main__``); nothing here is imported by a2kay.
"""

from __future__ import annotations

import math
from pathlib import Path

THREADS = 4
BATCH = 16


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _snapshot(repo: str) -> Path:
    from huggingface_hub import snapshot_download  # noqa: PLC0415

    return Path(snapshot_download(repo, local_files_only=True))


class Torch:
    """Today's path: ``AutoModelForSequenceClassification`` fp32 on CPU."""

    def __init__(self, repo: str, max_len: int = 2048) -> None:
        import torch  # noqa: PLC0415
        from transformers import AutoModelForSequenceClassification, AutoTokenizer  # noqa: PLC0415

        torch.set_num_threads(THREADS)
        path = _snapshot(repo)
        self._torch = torch
        self._tok = AutoTokenizer.from_pretrained(path)
        self._net = AutoModelForSequenceClassification.from_pretrained(path, dtype=torch.float32).eval()
        self._max_len = max_len

    def score(self, q: str, ps: list[str]) -> tuple[list[float], int]:
        out: list[float] = []
        ntok = 0
        with self._torch.no_grad():
            for i in range(0, len(ps), BATCH):
                chunk = ps[i : i + BATCH]
                enc = self._tok(
                    [q] * len(chunk), chunk, truncation="only_second", padding=True, max_length=self._max_len, return_tensors="pt"
                )
                ntok += int(enc["attention_mask"].sum())
                out += [sigmoid(x) for x in self._net(**enc).logits.view(-1).float().tolist()]
        return out, ntok


class Onnx:
    """An ONNX export on onnxruntime, tokenized by ``tokenizers`` from the repo's ``tokenizer.json``."""

    def __init__(self, repo: str, max_len: int = 2048, file: str = "onnx/model_int8.onnx") -> None:
        import numpy as np  # noqa: PLC0415
        import onnxruntime as ort  # noqa: PLC0415
        from tokenizers import Tokenizer  # noqa: PLC0415

        path = _snapshot(repo)
        self._np = np
        self._tok = Tokenizer.from_file(str(path / "tokenizer.json"))
        self._tok.enable_truncation(max_length=max_len, strategy="only_second")
        self._tok.enable_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = THREADS
        so.inter_op_num_threads = 1
        self._sess = ort.InferenceSession(str(path / file), so, providers=["CPUExecutionProvider"])
        self._inputs = {i.name for i in self._sess.get_inputs()}

    def score(self, q: str, ps: list[str]) -> tuple[list[float], int]:
        np = self._np
        out: list[float] = []
        ntok = 0
        for i in range(0, len(ps), BATCH):
            chunk = ps[i : i + BATCH]
            encs = self._tok.encode_batch(list(zip([q] * len(chunk), chunk, strict=True)))
            feed = {
                "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
            }
            if "token_type_ids" in self._inputs:
                feed["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
            ntok += int(feed["attention_mask"].sum())
            logits = np.asarray(self._sess.run(None, feed)[0]).reshape(len(chunk), -1)[:, 0]
            out += [sigmoid(float(x)) for x in logits]
        return out, ntok


class Gguf:
    """bge-reranker-v2-m3 as GGUF on llama.cpp, rank pooling, one pair per decode.

    llama-cpp-python 0.3.36 has rank pooling at the C level (``pooling_type=4``;
    ``llama_get_embeddings_seq`` returns the score) but not in its high-level API:
    ``Llama.embed`` tokenizes each input as one plain text (no pair, no special tokens) and
    reads ``n_embd`` floats where rank pooling writes one. So the pair is built here as the
    HF tokenizer builds it (``<s> q </s></s> p </s>``, verified token-for-token) and decoded
    through the batch API.
    """

    def __init__(self, repo: str, file: str, max_len: int = 2048) -> None:
        import llama_cpp  # noqa: PLC0415
        from huggingface_hub import hf_hub_download  # noqa: PLC0415

        self._lc = llama_cpp
        self._llm = llama_cpp.Llama(
            model_path=hf_hub_download(repo, file, local_files_only=True),
            embedding=True,
            pooling_type=llama_cpp.LLAMA_POOLING_TYPE_RANK,
            n_ctx=max_len,
            n_batch=max_len,
            n_ubatch=max_len,
            n_threads=THREADS,
            n_threads_batch=THREADS,
            n_gpu_layers=0,
            verbose=False,
        )
        self._max_len = max_len
        self._bos, self._eos = self._llm.token_bos(), self._llm.token_eos()

    def pair_tokens(self, q: str, p: str) -> list[int]:
        ends = (self._bos, self._eos)
        qt = [t for t in self._llm.tokenize(q.encode(), add_bos=False, special=False) if t not in ends]
        pt = [t for t in self._llm.tokenize(p.encode(), add_bos=False, special=False) if t not in ends]
        room = self._max_len - len(qt) - 4
        return [self._bos, *qt, self._eos, self._eos, *pt[:room], self._eos]

    def score(self, q: str, ps: list[str]) -> tuple[list[float], int]:
        out: list[float] = []
        ntok = 0
        llm = self._llm
        for p in ps:
            toks = self.pair_tokens(q, p)
            ntok += len(toks)
            llm._batch.reset()  # noqa: SLF001 — the batch API is the only way in (class docstring)
            llm._ctx.kv_cache_clear()  # noqa: SLF001
            llm._batch.add_sequence(toks, 0, True)  # noqa: SLF001, FBT003
            llm._ctx.decode(llm._batch)  # noqa: SLF001
            ctx = llm._ctx  # noqa: SLF001
            if ctx is None or ctx.ctx is None:
                msg = "the llama.cpp context is not loaded"
                raise RuntimeError(msg)
            out.append(sigmoid(float(self._lc.llama_get_embeddings_seq(ctx.ctx, 0)[0])))
        return out, ntok


#: The candidates measured in docs/research/2026-10-rerank-without-torch.md: name -> (venv, factory args).
CANDIDATES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "torch-fp32": ("torch", "torch", ("BAAI/bge-reranker-v2-m3",)),
    "gguf-q8_0": ("gguf", "gguf", ("gpustack/bge-reranker-v2-m3-GGUF", "bge-reranker-v2-m3-Q8_0.gguf")),
    "gguf-q4_k_m": ("gguf", "gguf", ("gpustack/bge-reranker-v2-m3-GGUF", "bge-reranker-v2-m3-Q4_K_M.gguf")),
    "onnx-m3-int8": ("onnx", "onnx", ("onnx-community/bge-reranker-v2-m3-ONNX",)),
    "onnx-m3-fp32": ("onnx", "onnx", ("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model.onnx")),
    "onnx-m3-uint8": ("onnx", "onnx", ("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_uint8.onnx")),
    "onnx-jina-turbo-int8": ("onnx", "onnx", ("jinaai/jina-reranker-v1-turbo-en",)),
    "onnx-bge-base-int8": ("onnx", "onnx", ("Xenova/bge-reranker-base",)),
}


def build(name: str) -> Torch | Onnx | Gguf:
    _venv, backend, args = CANDIDATES[name]
    if backend == "torch":
        return Torch(args[0])
    if backend == "gguf":
        return Gguf(args[0], args[1])
    # bge-reranker-base has 512 positions; the others read the whole pair.
    return Onnx(args[0], 512 if "bge-reranker-base" in args[0] else 2048, *args[1:])
