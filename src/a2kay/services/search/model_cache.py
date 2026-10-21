"""The search models in the Hugging Face cache, at pinned revisions (ADR 0066 decision 4).

Search loads its two models offline only (``embed.py``, ``rerank.py``): a missing file is a
``SearchAssetMissingError``, never a download on a request. Getting them into the cache is this
module's job, done ahead of serving: ``a2kay models pull``, or the HTTP server's ``models``
readiness stage when a file is missing. Each file is pinned by repository, commit, size and
SHA-256: the check is a stat of the pinned snapshot (no network), a pull downloads only what
is missing, and a downloaded file is hashed before it counts.

The loaders ask the cache for ``main`` (the shelf's ``LlamaCppEmbedder`` takes no revision),
and offline the cache answers ``main`` from its ``refs/main`` file. So the pinned commit is also
written there: a loader then reads the pinned snapshot, and a cache whose ``main`` named an
older snapshot is pointed at the pin without a download.

The network is one seam, :func:`fetch_from_hub`, and the pins are :data:`PINNED`: the use-case
scenarios replace both with a fake hub over an empty ``HF_HOME``.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, override

from atomic_io import atomic_write_text

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed, rerank

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

#: Told the bytes of the file being fetched so far.
type FileProgress = Callable[[int], None]
#: Fetches one file into the cache and returns where it landed (the snapshot path).
type Fetch = Callable[["ModelFile", Path, FileProgress], Path]

#: The commit of ``ggml-org/embeddinggemma-300M-GGUF`` a2kay serves (main on 2026-10-20).
EMBED_REVISION = "0f741b5a6585bd53aeb15cd1372c56f2a0f65e12"
#: The commit of ``BAAI/bge-reranker-v2-m3`` a2kay serves (main on 2026-10-20).
RERANK_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
_HASH_CHUNK = 1 << 20


@dataclass(frozen=True)
class ModelFile:
    """One file of a model repository, pinned: the commit it is read at, its size and SHA-256."""

    repo: str
    revision: str
    name: str
    size: int
    sha256: str

    def label(self) -> str:
        return f"{self.repo}/{self.name}@{self.revision[:12]}"


_RERANK_REPO = rerank.MODELS[rerank.DEFAULT].name

#: What search needs: the embedder's GGUF file, and the reranker's weights and tokenizer.
PINNED: tuple[ModelFile, ...] = (
    ModelFile(
        embed.GGUF_REPO, EMBED_REVISION, embed.GGUF_FILE, 333590944, "b5ce9d77a3fc4b3b39ccb5643c36777911cc4eb46a66962eadfa3f5f60490d63"
    ),
    ModelFile(_RERANK_REPO, RERANK_REVISION, "config.json", 795, "13dcd6c31d9fec9d1d8e158702072f62d7fa7d312a64b9fe057bec9a08cfe41a"),
    ModelFile(
        _RERANK_REPO, RERANK_REVISION, "model.safetensors", 2271071852, "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286"
    ),
    ModelFile(
        _RERANK_REPO,
        RERANK_REVISION,
        "sentencepiece.bpe.model",
        5069051,
        "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
    ),
    ModelFile(
        _RERANK_REPO, RERANK_REVISION, "special_tokens_map.json", 964, "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835"
    ),
    ModelFile(
        _RERANK_REPO, RERANK_REVISION, "tokenizer.json", 17098273, "69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15"
    ),
    ModelFile(
        _RERANK_REPO, RERANK_REVISION, "tokenizer_config.json", 1173, "7e4c1cc848840aeccdd763458c18dd525eb0f795c992e00ebe9c28554e7db2d4"
    ),
)


def hub_cache_dir() -> Path:
    """The Hugging Face hub cache this process's loaders read: ``HF_HUB_CACHE``, else ``HF_HOME/hub``."""
    explicit = os.environ.get("HF_HUB_CACHE")
    if explicit:
        return Path(explicit)
    home = os.environ.get("HF_HOME")
    return (Path(home) if home else Path.home() / ".cache" / "huggingface") / "hub"


def repo_dir(cache: Path, repo: str) -> Path:
    """A repository's folder in the hub cache (``models--<org>--<name>``)."""
    return cache / ("models--" + repo.replace("/", "--"))


def snapshot_path(cache: Path, file: ModelFile) -> Path:
    """Where the cache keeps ``file`` at its pinned commit."""
    return repo_dir(cache, file.repo) / "snapshots" / file.revision / file.name


def fetch_from_hub(file: ModelFile, cache: Path, progress: FileProgress) -> Path:
    """Download ``file`` from the Hugging Face Hub into ``cache`` at its commit, telling ``progress``."""
    from huggingface_hub import hf_hub_download  # noqa: PLC0415 — only a pull pays for it
    from huggingface_hub.utils import tqdm  # noqa: PLC0415

    class _Bar(tqdm):
        """huggingface_hub's progress hook, silent: it counts the file's bytes for ``progress``."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            kwargs["disable"] = True
            self._bytes = int(kwargs.get("initial") or 0)
            super().__init__(*args, **kwargs)

        @override
        def update(self, n: float | None = 1) -> bool | None:
            self._bytes += int(n or 0)
            progress(self._bytes)
            return super().update(n)

        # Present, so a xet download counts its bytes once: through `update`, not again as transfer.
        def update_transfer(self, n: int) -> None:
            pass

        def set_transfer_postfix_str(self, s: str = "", *, refresh: bool = True) -> None:
            pass

    return Path(hf_hub_download(file.repo, file.name, revision=file.revision, cache_dir=cache, local_files_only=False, tqdm_class=_Bar))


class ModelCache:
    """The pinned model files in one hub cache: which are missing, and pulling them."""

    def __init__(self, cache: Path, files: Sequence[ModelFile], fetch: Fetch) -> None:
        self.cache = cache
        self.files = tuple(files)
        self._fetch = fetch

    @classmethod
    def from_env(cls) -> ModelCache:
        """The cache this process's loaders read, holding :data:`PINNED`, fetched from the Hub."""
        return cls(hub_cache_dir(), PINNED, fetch_from_hub)

    def missing(self) -> list[ModelFile]:
        """The files not at their pinned commit and size (a stat each, no network, no hashing)."""
        out: list[ModelFile] = []
        for file in self.files:
            path = snapshot_path(self.cache, file)
            if not path.is_file() or path.stat().st_size != file.size:
                out.append(file)
        return out

    def pin_main(self) -> None:
        """Point each repository's ``main`` at its pinned commit, where it names another."""
        for repo, revision in dict.fromkeys((f.repo, f.revision) for f in self.files):
            ref = repo_dir(self.cache, repo) / "refs" / "main"
            if not ref.is_file() or ref.read_text(encoding="utf-8").strip() != revision:
                ref.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_text(ref, revision)

    def pull(
        self,
        files: Sequence[ModelFile] | None = None,
        *,
        progress: Callable[[int, int], None] | None = None,
        say: Callable[[str], None] | None = None,
    ) -> None:
        """Fetch ``files`` (default: the missing ones), verify each, then pin ``main``.

        ``progress`` hears the bytes fetched of all of them; ``say`` one line as each file
        starts and as it is verified. A file that fails to fetch or to verify raises
        :class:`SearchAssetMissingError` naming it; one that fetched but did not verify is
        removed, so the next pull fetches it again.
        """
        todo = self.missing() if files is None else list(files)
        total = sum(f.size for f in todo)
        done = 0
        for file in todo:
            if say is not None:
                say(f"pulling {file.label()} ({_megabytes(file.size)})")
            base = done

            def report(n: int, base: int = base) -> None:
                if progress is not None:
                    progress(min(base + n, total), total)

            try:
                path = self._fetch(file, self.cache, report)
            except Exception as exc:
                msg = f"pulling {file.label()} failed: {exc}"
                raise SearchAssetMissingError(msg, details={"asset": file.label()}) from exc
            _verify(file, path)
            done = base + file.size
            report(file.size)
            if say is not None:
                say(f"{file.label()} verified")
        self.pin_main()


def _verify(file: ModelFile, path: Path) -> None:
    """``path`` holds ``file``'s pinned bytes; otherwise it is removed and the pull refused."""
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    if size == file.size and digest.hexdigest() == file.sha256:
        return
    blob = path.resolve()
    path.unlink(missing_ok=True)
    blob.unlink(missing_ok=True)
    got, want = f"{size} bytes, sha256 {digest.hexdigest()[:12]}", f"{file.size} bytes, sha256 {file.sha256[:12]}"
    msg = f"{file.label()} does not match its pin: {got}, expected {want}"
    raise SearchAssetMissingError(msg, details={"asset": file.label()})


def _megabytes(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB"


__all__ = ["EMBED_REVISION", "PINNED", "RERANK_REVISION", "ModelCache", "ModelFile", "fetch_from_hub", "hub_cache_dir", "snapshot_path"]
