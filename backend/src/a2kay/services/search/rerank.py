"""Cross-encoder reranking for the related tier — a2kay policy over a local model (find-fuzzy-tier).

A reranker reads the query and one passage together and says how well the passage
answers it, which two independent rank lists (BM25, cosine) cannot. It is the same
class of model as the embedder already in the engine: non-generative, local, no API.

a2kay owns the model *choice* here; the mechanism (load once, lazily, offline; score pairs in
batches) sits in :class:`LocalReranker`: the int8 ONNX export of bge-reranker-v2-m3
(``onnx/model_int8.onnx``, one 545 MiB file) on onnxruntime, tokenized by ``tokenizers``, with no
torch and no transformers. Against the fp32 export it replaced, on the 108-query eval, nDCG@10 is
unchanged at 0.877, p50 goes from 4.7 s to 1.9 s, p95 from 6.4 s to 2.7 s, and the download from
2.2 GB to 545 MiB (a2kay-6x01.34; docs/research/2026-10-rerank-without-torch.md, a2kay-d7za). It can move to the shelf as
``anyrerank`` (that note's §6). A missing model fails loud as ``SearchAssetMissingError``, as
the embedder does.

Two models read a ``find`` (``fuzzy.rerank``): the small first stage (``mmarco-mminilm``) over every
candidate, then bge over the best few. Under ``serve`` the search-warm service loads both ahead
of the first ``find`` (reranker-warmup): it claims each model with :func:`expect` when it starts
and loads it with :func:`warm` once the embedder is up. While either claim stands,
:func:`warming` is true for it and a ``find`` keeps the fused order rather than wait for the load;
without a warm service (CLI, tests) the first :func:`score` loads it inline, as before.

Tests never load it: they replace :func:`score` and :func:`load` (the module-level seams, as
with ``embed.embed_query``). An a2kay a test starts as a child honours ``A2KAY_FAKE_MODELS``
(``embed.FAKE_MODELS_ENV``) instead: :func:`score` then rates every passage alike and
:func:`load` loads nothing.
"""

from __future__ import annotations

import math
import platform
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_proc.cpus import available_cpus

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search.embed import models_faked

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy as np
    from numpy.typing import NDArray
    from onnxruntime import InferenceSession
    from tokenizers import Tokenizer


@dataclass(frozen=True)
class RerankModel:
    """One cross-encoder as an ONNX export: its repository and the files a load reads from it."""

    repo: str
    #: The graph: one self-contained file, with no external-data file beside it. ``{arch}`` stands
    #: for :func:`arch`, for a repository that ships one quantised graph per CPU family.
    graph: str
    tokenizer: str = "tokenizer.json"
    #: Question and passage together: the 512 bge-reranker-v2-m3 is fine-tuned at (its card's
    #: usage example and training script). A chunk is ~1,100 characters, some 300 tokens, so
    #: this reads it whole; only a dense table runs over and is cut. Attention cost and memory
    #: grow with the square of this: at 2048 a batch of 16 long pairs took 66 s and 9.5 GiB on
    #: 4 threads, at 512 10 s and 2.4 GiB (a2kay-6x01.34).
    max_tokens: int = 512
    #: How many pairs a ``find`` hands this model (the first stage reads every candidate, bge the best
    #: few): the warm-up's throwaway call scores this many, so the batches it sizes are a find's.
    warm_pairs: int = 16

    def graph_file(self, machine: str | None = None) -> str:
        """The graph's file in the repository, for ``machine`` (default: this one)."""
        return self.graph.format(arch=arch(machine))


#: The CPU families a quantised graph is built for (``model_qint8_<family>.onnx``): Apple Silicon
#: and ARM Linux, or x86-64 (the VNNI build runs on any x86-64 CPU, fastest with AVX512-VNNI).
ARCHS = ("arm64", "avx512_vnni")


def arch(machine: str | None = None) -> str:
    """The member of :data:`ARCHS` for ``machine`` (``platform.machine()``): arm64 for ``arm64``/``aarch64``, else x86."""
    name = (platform.machine() if machine is None else machine).lower()
    return "arm64" if name in {"arm64", "aarch64"} else "avx512_vnni"


MODELS = {
    # The onnx-community export declares no licence on its card or in its tags (checked
    # 2026-10-21). The model it converts, BAAI/bge-reranker-v2-m3, is Apache-2.0, which allows
    # redistributing a converted copy, and a conversion carries the base model's licence.
    # Read to 256 tokens, not the 512 it is trained at: on the long retrieval corpus (chunks as long as
    # real ones, half of the pairs over 256 tokens) nDCG@10 is 0.8095 at 256, 0.8100 at 384, 0.8114 at
    # 512, and a find takes p50 2.0 s, 2.7 s, 2.8 s; only the best dozen reach it (a2kay-6x01.42, ADR 0069).
    "bge-reranker-v2-m3": RerankModel("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_int8.onnx", max_tokens=256, warm_pairs=12),
    # The first stage: Apache-2.0 (card), 118M, mMARCO-trained (RU included); the 113 MiB int8 graph
    # of the CPU family. The repository's arm64, avx512 and avx512_vnni files are the same bytes.
    "mmarco-mminilm": RerankModel(
        "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "onnx/model_qint8_{arch}.onnx", max_tokens=256, warm_pairs=30
    ),
}
#: The main reranker a2kay ships. Apache-2.0 (the base model), EN + RU.
DEFAULT = "bge-reranker-v2-m3"

#: onnxruntime's intra-op threads: the four the research measured, fewer on a smaller machine.
#: More buys little on one ``find``'s ~50 pairs, and the CPU is shared with the embedder.
#: Counted over the CPUs the container may use (its quota), not the host's cores (``available_cpus``).
MAX_THREADS = 4
#: XLM-RoBERTa's padding token; `tokenizers` pads with id 0 (its `<s>`) unless told.
_PAD = "<pad>"


class LocalReranker:
    """A local ONNX cross-encoder on onnxruntime (CPU): P(relevant) per (query, passage)."""

    def __init__(self, model: RerankModel, *, batch: int = 16, offline: bool = True) -> None:
        self.model = model
        self._batch = batch
        self._offline = offline
        self._lock = threading.Lock()
        #: Held while the model runs: one batch at a time through the one session.
        self._run = threading.Lock()
        self._loaded: tuple[Tokenizer, InferenceSession, frozenset[str], int] | None = None
        #: The tokenizer and its pad id, once parsed; see :meth:`load_tokenizer`.
        self._tokenizer: tuple[Tokenizer, int] | None = None
        self._tokenizer_lock = threading.Lock()

    def load_tokenizer(self) -> None:
        """Parse the tokenizer now (blocking), if it is not parsed.

        ``Tokenizer.from_file`` holds the GIL for 0.6 to 0.8 s (a 250k-piece Unigram vocabulary), which stalls
        the event loop whatever thread it runs in. Split from the session so serve can pay it before it
        publishes the MCP surface, where no agent call waits on it (a2kay-6x01.48)."""
        _ = self._tokenizer_parsed()

    def _tokenizer_parsed(self) -> tuple[Tokenizer, int]:
        with self._tokenizer_lock:
            if self._tokenizer is None:
                try:
                    self._tokenizer = self._parse_tokenizer()
                except Exception as exc:
                    msg = f"rerank model {self.model.repo!r} could not be loaded (offline={self._offline}): {exc}"
                    raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            return self._tokenizer

    def _parse_tokenizer(self) -> tuple[Tokenizer, int]:
        from huggingface_hub import hf_hub_download  # noqa: PLC0415
        from tokenizers import Tokenizer  # noqa: PLC0415

        # Lazy: model_cache pins this module's model. Its cache dir is read now, not at import.
        from a2kay.services.search.model_cache import hub_cache_dir  # noqa: PLC0415

        m = self.model
        path = hf_hub_download(m.repo, m.tokenizer, cache_dir=hub_cache_dir(), local_files_only=self._offline)
        tok = Tokenizer.from_file(path)
        # The pair as the model was trained on it: the passage is what gets cut. `longest_first`
        # cuts only the passage while the question is under half the budget (any question a
        # `find` asks); a longer question is cut too, where `only_second` would fail the call.
        tok.enable_truncation(max_length=m.max_tokens, strategy="longest_first")
        # No padding here: `score` pads each batch to its own longest pair, after sorting by length.
        pad_id: int | None = tok.token_to_id(_PAD)
        return tok, 0 if pad_id is None else pad_id

    def load(self) -> None:
        """Load the model now (blocking), if it is not loaded."""
        _ = self._ensure()

    def _ensure(self) -> tuple[Tokenizer, InferenceSession, frozenset[str], int]:
        with self._lock:
            if self._loaded is not None:
                return self._loaded
            try:
                self._loaded = self._open()
            except Exception as exc:
                msg = f"rerank model {self.model.repo!r} could not be loaded (offline={self._offline}): {exc}"
                raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            return self._loaded

    def _open(self) -> tuple[Tokenizer, InferenceSession, frozenset[str], int]:
        import onnxruntime as ort  # noqa: PLC0415 — heavy, lazy
        from huggingface_hub import hf_hub_download  # noqa: PLC0415

        from a2kay.services.search.model_cache import hub_cache_dir  # noqa: PLC0415

        m = self.model
        graph = Path(hf_hub_download(m.repo, m.graph_file(), cache_dir=hub_cache_dir(), local_files_only=self._offline))
        tok, pad_id = self._tokenizer_parsed()
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(MAX_THREADS, available_cpus())
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
        return tok, session, frozenset(i.name for i in session.get_inputs()), pad_id

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """P(relevant) of each passage to ``query``, in the passages' order.

        Called from worker threads (a ``find`` each); one at a time on the one model.
        """
        if not passages:
            return []
        import numpy as np  # noqa: PLC0415 — onnxruntime's own dependency, lazy with it

        tok, session, inputs, pad = self._ensure()
        encs = tok.encode_batch([(query, p) for p in passages])
        # Shortest first, so a batch is padded to its own longest pair and a long passage costs
        # only the batch it lands in. Each pair is scored on its own tokens under the attention
        # mask, so the order moves no score.
        ids: list[list[int]] = [e.ids for e in encs]
        lengths = [len(row) for row in ids]
        order = sorted(range(len(encs)), key=lengths.__getitem__)
        scores = [0.0] * len(encs)
        with self._run:
            for i in range(0, len(order), self._batch):
                idx = order[i : i + self._batch]
                width = max(lengths[j] for j in idx)
                feed = {
                    "input_ids": _pad([encs[j].ids for j in idx], width, pad),
                    "attention_mask": _pad([encs[j].attention_mask for j in idx], width, 0),
                }
                if "token_type_ids" in inputs:
                    feed["token_type_ids"] = _pad([encs[j].type_ids for j in idx], width, 0)
                result = session.run(None, feed)
                logits = np.asarray(result[0]).reshape(len(idx), -1)[:, 0]
                for j, x in zip(idx, logits, strict=True):
                    scores[j] = _sigmoid(float(x))
        return scores


def _pad(rows: list[list[int]], width: int, value: int) -> NDArray[np.int64]:
    """``rows`` as one int64 array, each padded on the right with ``value`` to ``width``."""
    import numpy as np  # noqa: PLC0415 — onnxruntime's own dependency, lazy with it

    out = np.full((len(rows), width), value, dtype=np.int64)
    for k, row in enumerate(rows):
        out[k, : len(row)] = row
    return out


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


_rerankers: dict[str, LocalReranker] = {}
#: Models a warm-up has claimed and not yet finished loading.
_warming: set[str] = set()
#: Models a warm-up has loaded, and those whose warm-up load failed (find loads them on demand).
_warmed: set[str] = set()
_failed: set[str] = set()


def _reranker(model: str) -> LocalReranker:
    reranker = _rerankers.get(model)
    if reranker is None:
        reranker = _rerankers.setdefault(model, LocalReranker(MODELS[model]))
    return reranker


def score(query: str, passages: Sequence[str], model: str = DEFAULT) -> list[float]:
    """P(relevant) of each passage to ``query`` under ``model`` (a key of :data:`MODELS`)."""
    if models_faked():
        return [0.5] * len(passages)
    return _reranker(model).score(query, passages)


def load_tokenizers(models: Sequence[str]) -> None:
    """Parse the tokenizers of ``models`` now (blocking), so a later :func:`load` finds them parsed.

    A missing file raises ``SearchAssetMissingError``."""
    if models_faked():
        return
    for model in models:
        _reranker(model).load_tokenizer()


def load(model: str = DEFAULT) -> None:
    """Load ``model`` now (blocking); a missing model raises ``SearchAssetMissingError``."""
    if models_faked():
        return
    _reranker(model).load()


def expect(model: str = DEFAULT) -> None:
    """Claim the load of ``model`` for a warm-up: until :func:`warm` or :func:`release`, :func:`warming` is true."""
    _warming.add(model)


def release(model: str = DEFAULT) -> None:
    """Drop the claim: the next :func:`score` loads the model itself."""
    _warming.discard(model)


def warmed(model: str = DEFAULT) -> bool:
    """Whether a warm-up loaded ``model`` and it has not failed since: the only state a keep-warm touch may score under."""
    return model in _warmed and model not in _failed


def warming(model: str = DEFAULT) -> bool:
    """Whether a warm-up holds the load of ``model`` (a ``find`` should not wait on it)."""
    return model in _warming


#: The throwaway pair a warm-up scores: fictional and fixed, repeated to run past any model's token
#: limit so each pair fills the model's whole width, as a real chunk of ~1,100 characters does.
_WARM_QUERY = "what did Robin Vale decide about the Acme renewal"
_WARM_PASSAGE = "Robin Vale and the Acme team met at Zephyr House to settle the renewal, the budget and who owns the next review. " * 12


def warm(model: str = DEFAULT) -> None:
    """Load ``model`` for a warm-up and run it once at a ``find``'s shape, then drop its claim
    whether that succeeded or not.

    Opening a session is not the whole first-call cost: the first run pages the weights in and
    sizes the runtime's buffers (13.9 s against 3.7 s warm on the Mac). One throwaway
    :func:`score` over ``warm_pairs`` full-width pairs pays it here, off any ``find``.

    The outcome is kept for :func:`status`: a failed load leaves the model ``failed`` there."""
    try:
        load(model)
        _ = score(_WARM_QUERY, [_WARM_PASSAGE] * MODELS[model].warm_pairs, model)
        _failed.discard(model)
        _warmed.add(model)
    except BaseException:
        _failed.add(model)
        raise
    finally:
        release(model)


def status(models: Sequence[str]) -> dict[str, object]:
    """Where the warm-up of ``models`` stands, for ``/healthz``: ``off`` (no models), ``failed``
    (a load failed; ``find`` loads it on demand and fails loud there), ``ready`` (all loaded), else
    ``warming``. ``models`` are named as they load, the first stage first."""
    if not models:
        return {"state": "off", "models": []}
    if any(m in _failed for m in models):
        state = "failed"
    elif all(m in _warmed for m in models):
        state = "ready"
    else:
        state = "warming"
    return {"state": state, "models": list(models)}
