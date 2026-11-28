"""The search models in the Hugging Face cache, at pinned revisions (ADR 0066 decision 4).

Search loads its three models offline only (``embed.py``, ``rerank.py``): a missing file is a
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
import http.client
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from process_lock import LockHeldError, ProcessLock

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
#: The commit of ``onnx-community/bge-reranker-v2-m3-ONNX`` a2kay serves (main on 2026-10-21).
RERANK_REVISION = "6f5ff65298512715a1e669753bc754d2bc8f367b"
#: The commit of ``cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`` a2kay serves (main on 2026-10-22).
FIRST_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
_HASH_CHUNK = 1 << 20
_ATTEMPTS = 5
_RETRY_DELAY = 2.0
_TIMEOUT = 60.0
_STALE_SECONDS = 3600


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


_RERANK = rerank.MODELS[rerank.DEFAULT]
_FIRST = rerank.MODELS["mmarco-mminilm"]

#: The first stage's graph for each CPU family (``rerank.ARCHS``), as the Hub's LFS metadata gives
#: them at ``FIRST_REVISION``. The repository's arm64 and x86 files are the same bytes (one blob).
FIRST_GRAPHS: dict[str, ModelFile] = {
    family: ModelFile(
        _FIRST.repo,
        FIRST_REVISION,
        _FIRST.graph.format(arch=family),
        118620017,
        "1825907d6c1a9001ff78124780bbde20a614a8c3df3b63409cf3c72c6fe5c8b4",
    )
    for family in rerank.ARCHS
}

#: What search needs: the embedder's GGUF file, the main reranker's int8 ONNX graph and tokenizer,
#: and the first stage's tokenizer and the graph of this machine's CPU family (only that one is pulled).
PINNED: tuple[ModelFile, ...] = (
    ModelFile(
        embed.GGUF_REPO, EMBED_REVISION, embed.GGUF_FILE, 333590944, "b5ce9d77a3fc4b3b39ccb5643c36777911cc4eb46a66962eadfa3f5f60490d63"
    ),
    ModelFile(_RERANK.repo, RERANK_REVISION, _RERANK.graph, 570727094, "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d"),
    ModelFile(
        _RERANK.repo, RERANK_REVISION, _RERANK.tokenizer, 17082900, "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3"
    ),
    FIRST_GRAPHS[rerank.arch()],
    ModelFile(_FIRST.repo, FIRST_REVISION, _FIRST.tokenizer, 17082660, "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626"),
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
    """Download ``file`` from the Hub into ``cache`` at its commit, resuming a partial one, telling ``progress``.

    ``huggingface_hub`` resumes only inside one process (its partial file is named for the
    process), so a killed pull restarted from zero and left the dead one behind. This keeps
    one partial per pinned file (``blobs/<sha256>.partial``) and asks the Hub for the rest with
    an HTTP ``Range`` (honoured across its redirect to the CDN, xet-backed files included).
    The finished blob is renamed to ``blobs/<sha256>``, the name the cache gives an LFS file,
    and linked from the snapshot, which is where the offline loaders look.
    """
    endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    url = f"{endpoint}/{file.repo}/resolve/{file.revision}/{urllib.parse.quote(file.name)}"
    blobs = repo_dir(cache, file.repo) / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    blob, partial = blobs / file.sha256, blobs / f"{file.sha256}.partial"
    try:
        lock = ProcessLock.acquire(blobs / f"{file.sha256}.lock")
    except LockHeldError as exc:
        msg = f"another process is pulling {file.label()}"
        raise OSError(msg) from exc
    with lock:
        if not (blob.is_file() and blob.stat().st_size == file.size):
            _download(url, file, partial, progress)
            _ = partial.replace(blob)
        _drop_stale_incomplete(blobs)
    link = snapshot_path(cache, file)
    link.parent.mkdir(parents=True, exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(os.path.relpath(blob, link.parent))
    return link


def _download(url: str, file: ModelFile, partial: Path, progress: FileProgress) -> None:
    """Fill ``partial`` to the pinned size, continuing where it stands; retried, each retry a resume."""
    for attempt in range(_ATTEMPTS):
        have = partial.stat().st_size if partial.is_file() else 0
        if have > file.size:
            partial.unlink()
            have = 0
        if have == file.size:
            return
        progress(have)
        try:
            _stream(url, partial, have, progress)
        except (OSError, http.client.HTTPException):
            if attempt == _ATTEMPTS - 1:
                raise
            time.sleep(_RETRY_DELAY * (attempt + 1))
    if partial.stat().st_size != file.size:
        msg = f"{file.label()} ended at {partial.stat().st_size} of {file.size} bytes"
        raise OSError(msg)


def _stream(url: str, partial: Path, have: int, progress: FileProgress) -> None:
    """Append the bytes from ``have`` on to ``partial``; a server that ignores ``Range`` restarts it."""
    request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})  # noqa: S310 — https endpoint
    response: http.client.HTTPResponse
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:  # noqa: S310
        resumed: bool = response.status == HTTPStatus.PARTIAL_CONTENT
        done = have if resumed else 0
        with partial.open("ab" if resumed else "wb") as out:
            while chunk := cast("bytes", response.read(_HASH_CHUNK)):
                _ = out.write(chunk)
                done += len(chunk)
                progress(done)


def _drop_stale_incomplete(blobs: Path) -> None:
    """Remove the ``*.incomplete`` files ``huggingface_hub`` left here, unless one was written to lately."""
    for path in blobs.glob("*.incomplete"):
        if time.time() - path.stat().st_mtime > _STALE_SECONDS:
            path.unlink(missing_ok=True)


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


__all__ = [
    "EMBED_REVISION",
    "FIRST_GRAPHS",
    "FIRST_REVISION",
    "PINNED",
    "RERANK_REVISION",
    "ModelCache",
    "ModelFile",
    "fetch_from_hub",
    "hub_cache_dir",
    "snapshot_path",
]
