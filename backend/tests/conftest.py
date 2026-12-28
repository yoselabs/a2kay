"""Shared pytest fixtures.

This file was three lines and defined nothing until 2026-09-13, while 48 test
modules hand-rolled the same vault scaffold — 45 of them with the first eight
lines byte-identical. The copies had already drifted: one silently added
`ensure_git_files()` and nothing said why (it turned out to be load-bearing, and
now has its own fixture).

Everything here is a2kay's own policy. The generic test doubles it uses (hermetic
git, hermetic LLM env, the refusing `launchctl`, the hash embedder) are the shelf
packages' `testing` modules.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, override

import pytest
from any_llm.testing import hermetic_llm_env
from git_porcelain import Identity
from git_porcelain.testing import apply_hermetic_env
from launchd_agent.testing import refusing_launchctl_bin

from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.vault_format import write_format
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit.store import AuditStore
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.search.index import SearchStore
from a2kay.services.search.retrieval import Retrieval
from a2kay.services.validation import ValidationService
from tests._vault import NUMBERED, init_and_build, install_fixture_kinds, install_plugin

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from _typeshed import SupportsLenAndGetItem

    from a2kay.app import Components
    from a2kay.core.events import ChangeEventBus
    from a2kay.core.writes.write_scope import WriteScope
    from a2kay.services.entity.store import EntityStore
    from a2kay.services.indexes import SearchWriter

#: The instance name 56 of 61 call sites already used. It is load-bearing in
#: exactly two assertions (`routers/admin/test_admin_router.py`,
#: `services/test_feedback_store.py`); everywhere else it only picks the derived-data
#: directory segment, which `tmp_path` already makes unique per test.
DEFAULT_INSTANCE = "kay-test"

#: The plugin 61 of 75 `install_bootstrap` calls already used.
DEFAULT_PLUGIN = NUMBERED


@pytest.fixture(autouse=True)
def _a_text_find_meets_a_built_index(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A text ``find`` is refused while the search index is cold (a2kay-6x01.32); serve's warm service has
    built it by the time an agent asks. A unit test of ``find`` builds it where the find would, as that
    service has. The use cases drive the real refusal (``the search index is not built``)."""
    if "usecases" in request.node.path.parts:
        return

    async def built(self: Retrieval, guard: object, texts: Sequence[str] = ()) -> list[bool]:
        if self._search is not None and self._indexes is not None and not await asyncio.to_thread(self._search.is_built):
            await asyncio.to_thread(self._indexes.ensure)
        return [await asyncio.to_thread(self.wants_vector, t) for t in texts]

    monkeypatch.setattr(Retrieval, "require_built", built)


@dataclass
class Vault:
    """A scaffolded vault with its stores open.

    `layout`, `ontology` and `graph` are eager because almost every consumer needs
    all three. `audit` and `search` are not: each is a second DuckDB file plus a
    migration ladder, and only 7 and 3 call sites respectively ever touch them.
    Three modules already built the search store lazily by hand for exactly that
    reason.
    """

    layout: VaultLayout
    ontology: OntologyStore
    graph: GraphStore
    instance: str = DEFAULT_INSTANCE
    _audit: AuditStore | None = field(default=None, repr=False)
    _search: SearchStore | None = field(default=None, repr=False)

    @property
    def root(self) -> Path:
        """The vault directory — where entity markdown is written."""
        return self.layout.vault_root

    @property
    def audit(self) -> AuditStore:
        """The audit sidecar, opened on first access."""
        if self._audit is None:
            self._audit = AuditStore.open(self.layout.audit_log)
        return self._audit

    def search(self, *, build: bool = True) -> SearchStore:
        """The search sidecar, opened on first access.

        `build=False` skips the chunk-index build, which walks the whole vault —
        pass it when the test only needs the store to exist.
        """
        if self._search is None:
            store = SearchStore.open(self.layout.search_db)
            if build:
                store.build(self.root, self.ontology.schemas)
            self._search = store
        return self._search

    def validation(self) -> ValidationService:
        """A `ValidationService` over this vault's schemas and graph."""
        return ValidationService(schemas=self.ontology, ref_resolver=self.graph)

    def entity_router(
        self,
        *,
        validation: ValidationService | None = None,
        search: SearchWriter | None = None,
        write_scope: WriteScope | None = None,
        events: ChangeEventBus | None = None,
        store: EntityStore | None = None,
        retrieval: Retrieval | None = None,
    ) -> EntityRouter:
        """An `EntityRouter` over this vault; `wiring` passes `events`, `search`, `store`…

        36 modules built this by hand, each threading the default validation through.
        """
        return EntityRouter(
            vault_root=self.root,
            ontology=self.ontology,
            graph=self.graph,
            instance=self.instance,
            validation=validation,
            search=search,
            write_scope=write_scope,
            events=events,
            store=store,
            retrieval=retrieval,
        )

    def write(self, rel: str, text: str) -> Path:
        """Write `text` to `rel` inside the vault, creating parents."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def reindex(self) -> None:
        """Re-derive the graph from the vault on disk."""
        index_vault(self.root, self.ontology.schemas, self.graph)

    def close(self) -> None:
        """Close whichever stores were opened, in reverse order."""
        for store in (self._search, self._audit, self.graph):
            if store is not None:
                store.close()


def build_vault(
    tmp_path: Path,
    *,
    instance: str = DEFAULT_INSTANCE,
    plugin: str = DEFAULT_PLUGIN,
    git_files: bool = False,
) -> Vault:
    """Scaffold a throwaway vault and open its ontology + graph.

    Exposed as a function as well as a fixture: the few modules that need two
    vaults in one test, or a vault built mid-test, can call it directly.
    """
    layout = VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    if git_files:
        layout.ensure_git_files()
    install_plugin(layout, plugin=plugin)
    write_format(layout.vault_root)
    if plugin != "none":
        install_fixture_kinds(layout.ontology_dir)
    ontology = OntologyStore.for_layout(layout)
    ontology.load()
    return Vault(
        layout=layout,
        ontology=ontology,
        graph=GraphStore.open(layout.graph_db),
        instance=instance,
    )


class _VaultParams(TypedDict, total=False):
    instance: str
    plugin: str
    git_files: bool


def _params(request: pytest.FixtureRequest) -> _VaultParams:
    """Indirect-parameterization kwargs, or an empty dict.

    Used as `@pytest.mark.parametrize("vault", [{"plugin": "kernel"}], indirect=True)`.
    A kwargs dict rather than a bare value because there are three independent axes
    (`plugin`, `instance`, `git_files`) and a positional convention would not say which.
    """
    return _VaultParams(**(getattr(request, "param", None) or {}))


@pytest.fixture
def vault(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Vault]:
    """A scaffolded numbered-plugin vault at `kay-test`, with ontology and graph open.

    Function-scoped, and it has to be: `config_root` derives from `tmp_path`, the
    DuckDB sidecars hold a process-exclusive lock, and most consumers write to the
    vault and reindex — a shared one would leak entities between tests.
    """
    params = _params(request)
    built = build_vault(
        tmp_path,
        instance=params.get("instance", DEFAULT_INSTANCE),
        plugin=params.get("plugin", DEFAULT_PLUGIN),
        git_files=params.get("git_files", False),
    )
    yield built
    built.close()


@pytest.fixture
def git_vault(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Vault]:
    """`vault`, plus the `.gitignore` / `.gitattributes` a git-backed vault needs.

    Separate rather than a flag because `ensure_git_files()` is load-bearing for the
    three suites that use it: those two files are what make the seed `git commit`
    non-empty on a fresh vault, and without them the commit fails on an empty tree.
    """
    params = _params(request)
    built = build_vault(
        tmp_path, instance=params.get("instance", DEFAULT_INSTANCE), plugin=params.get("plugin", DEFAULT_PLUGIN), git_files=True
    )
    yield built
    built.close()


@pytest.fixture
def components(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Components]:
    """The fully wired `Components` graph over a throwaway vault.

    Distinct from `vault`: `build_components` scaffolds, opens all three stores and
    wires the six routers. Consumers of this want the wiring, not the raw stores.
    """
    params = _params(request)
    built = init_and_build(
        instance=params.get("instance", DEFAULT_INSTANCE),
        vault_root=tmp_path / "vault",
        config_root=tmp_path / "config",
        plugin=params.get("plugin", DEFAULT_PLUGIN),
    )
    yield built
    built.close()


#: The model cache, read before any test moves HOME. No test loads weights from it (ADR 0067):
#: what a real model embeds is an eval (`src/evals/models/`, `just eval models`).
_HF_HOME = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")

#: The identity every test git process commits as, a2kay's own included; the rest of the git
#: policy (no maintenance, no hooks, no signing, no template, no host config, no leaked
#: `GIT_DIR`) is the shelf's quiet set. A test that needs git's own defaults (a hook that must
#: run, no identity at all) deletes `GIT_CONFIG_COUNT`.
_GIT_IDENTITY = Identity("a2kay tests", "tests@a2kay.invalid")


@pytest.fixture(scope="session")
def _refusing_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder holding a `launchctl` that refuses, put first on PATH: no test reaches launchd."""
    return refusing_launchctl_bin(tmp_path_factory.mktemp("bin"))


#: The a2kay variables a run is started with on purpose: the tool-list snapshot is regenerated by
#: `A2KAY_UPDATE_SNAPSHOT=1 pytest tests/contracts/test_mcp_tool_list.py` (docs/agents/mcp.md).
_KEPT_FROM_THE_SHELL = frozenset({"A2KAY_UPDATE_SNAPSHOT"})


@pytest.fixture(autouse=True)
def _job_process_cap_ignores_the_machine_load(monkeypatch: pytest.MonkeyPatch) -> None:
    """A job's process cap is the user's running count at spawn plus a headroom. On a box several runs share, the
    count grows between the spawn and the job's own threads, so a job failed with "can't start new thread" while
    other suites ran. A test of a job asserts its result, not the host's load: the default headroom is large here.
    A test of the cap itself sends its own `nproc` and is unaffected."""
    from a2kay.services.jobs import runner  # noqa: PLC0415

    monkeypatch.setattr(runner, "_DEFAULT_NPROC", 8192)


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory, _refusing_bin: Path) -> None:
    """Every test runs with its own HOME and config home, git configured by the environment
    alone, no a2kay variable from the shell that started the run (but the snapshot switch), no LLM provider from the
    machine, and no real `launchctl`.

    A test that sets one of these itself wins: its own `monkeypatch` runs after this one."""
    hermetic_env(monkeypatch, tmp_path_factory.mktemp("home"), _refusing_bin)


def hermetic_env(monkeypatch: pytest.MonkeyPatch, home: Path, refusing_bin: Path) -> None:
    """What `_hermetic_env` sets, for a fixture wider than one test: a module-scoped fixture is
    set up before any test's own fixtures, so it applies this itself, under a
    `pytest.MonkeyPatch.context()` it holds for its lifetime."""
    for name in [n for n in os.environ if n.startswith("A2KAY_") and n not in _KEPT_FROM_THE_SHELL]:
        monkeypatch.delenv(name)
    apply_hermetic_env(monkeypatch, identity=_GIT_IDENTITY, home=home)
    hermetic_llm_env(monkeypatch)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("HF_HOME", _HF_HOME)
    monkeypatch.setenv("PATH", f"{refusing_bin}{os.pathsep}{os.environ.get('PATH', '')}")


@pytest.fixture(autouse=True)
def _attach_from_tmp(_hermetic_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Tests stage files to attach in their tmp folders; the suite allows the tmp root
    (attach-allowlist). A test of the allowlist sets its own ``A2KAY_ATTACH_DIRS``."""
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path_factory.getbasetemp()))


@pytest.fixture(autouse=True)
def _no_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite never loads the cross-encoder (find-fuzzy-tier, reranker-warmup): every passage scores
    alike, so the related tier keeps its fused order. A test that wants an order sets
    its own `rerank.score`; the retrieval eval (`python -m evals.retrieval`) does not
    load this file and runs the real model. A child a2kay gets the same from `A2KAY_FAKE_MODELS`
    (`_no_embedder`)."""
    from a2kay.services.search import rerank  # noqa: PLC0415 — keep the suite's import graph as it was

    def same(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", same)
    # Nor does the warm service load it; and no test inherits another's warm-up claim.
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "_warming", set())
    monkeypatch.setattr(rerank, "_warmed", set())
    monkeypatch.setattr(rerank, "_failed", set())


@pytest.fixture(autouse=True)
def _fresh_warm_state() -> Iterator[None]:
    """The warm-up's state (the embedder's, the background pass's counts and phase, the embedder's activity) is one per
    process; each test starts from, and leaves, the zeroed state, so none reads another's coverage."""
    from a2kay.services.search import warm as search_warm  # noqa: PLC0415 — keep the suite's import graph as it was

    search_warm.reset_state()
    yield
    search_warm.reset_state()


@pytest.fixture(autouse=True)
def _no_embedder(_hermetic_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nor does it load the embedding model or its vocabulary: with `A2KAY_FAKE_MODELS` set
    (`embed.FAKE_MODELS_ENV`), a vector is a hash of its text, so a search that embeds runs and
    ranks by its words, and every chunk counts as under the short limit. Set in the environment
    rather than patched in, so an a2kay the test starts as a child loads no model either. No test
    embeds for real (ADR 0067: that is the `models` eval); a test that wants other vectors, or long
    chunks, sets its own."""
    from a2kay.services.search import embed  # noqa: PLC0415 — keep the suite's import graph as it was

    monkeypatch.setenv(embed.FAKE_MODELS_ENV, "1")


def pytest_configure(config: pytest.Config) -> None:
    """Models are fake from the session's first moment (ADR 0067), not only inside a test: a
    module- or session-scoped fixture is set up before any function fixture, so `_no_embedder`
    alone came too late for one that embeds — it then loaded the real model, which passed only
    where the Hugging Face cache happened to hold it (the dev box) and failed in CI."""
    from a2kay.services.search import embed  # noqa: PLC0415 — keep the suite's import graph as it was

    os.environ[embed.FAKE_MODELS_ENV] = "1"
    # Bytecode is written, even where the shell says not to (`PYTHONDONTWRITEBYTECODE=1`, set by some agent
    # hosts): a child `a2kay serve` imports ~2200 modules, and without cached bytecode each one is compiled
    # from source, 2.5 CPU-s per child instead of 1.2. ~80 scenarios start a child (2026-12-01, a2kay-8dei).
    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
    sys.dont_write_bytecode = False
    # Pytest deletes all but the newest three `pytest-N` folders of its temp root when a session starts, so two checkouts
    # running the suite at the same time delete each other's live folders. One root per checkout; xdist workers inherit it.
    if "PYTEST_DEBUG_TEMPROOT" not in os.environ:
        root = Path(tempfile.gettempdir()) / f"a2kay-pytest-{hashlib.sha1(str(config.rootpath).encode()).hexdigest()[:8]}"  # noqa: S324 — a folder name, not a secret
        root.mkdir(exist_ok=True)
        os.environ["PYTEST_DEBUG_TEMPROOT"] = str(root)


@pytest.fixture(scope="session", autouse=True)
def _no_disk_flush() -> Iterator[None]:
    """`os.fsync` returns at once in this process. A flush is what makes a write survive a power
    loss, and no test cuts the power: what an atomic write guarantees a reader (the old file or
    the new, never half of one) is the rename's, not the flush's. On the dev box each flush waits
    10-12 ms on the disk every other gate shares, and a scenario makes dozens. A child process
    (a server, a job) still flushes."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "fsync", lambda _fd: None)
        patch.setattr(sqlite3, "connect", _unflushed_sqlite(sqlite3.connect))
        yield


_SYNCHRONOUS = re.compile(r"\s*PRAGMA\s+synchronous\s*=", re.IGNORECASE)


def _unflushed_sqlite(connect: Callable[..., sqlite3.Connection]) -> Callable[..., sqlite3.Connection]:
    """`sqlite3.connect`, opening connections that never flush (`PRAGMA synchronous=OFF`, kept
    when a store asks for another level).

    SQLite flushes in C, past `os.fsync`: a new sidecar's switch to WAL alone flushes its journal,
    its file and its folder, and every store opens three or four sidecars. That was ~40% of the
    wall time of a module that builds a vault per test. WAL, locking and every read stay real."""

    def connect_unflushed(*args: object, **kwargs: object) -> sqlite3.Connection:
        base = kwargs.pop("factory", sqlite3.Connection)
        assert isinstance(base, type) and issubclass(base, sqlite3.Connection)

        class Unflushed(base):
            @override
            def execute(self, sql: str, parameters: SupportsLenAndGetItem[object] | Mapping[str, object] = (), /) -> sqlite3.Cursor:
                return super().execute("PRAGMA synchronous=OFF" if _SYNCHRONOUS.match(sql) else sql, parameters)

        conn = connect(*args, factory=Unflushed, **kwargs)
        # A file that is no database refuses even this; the store's own first statement then
        # meets that refusal where it looks for it (`sqlite3.connect` itself reads nothing).
        with contextlib.suppress(sqlite3.DatabaseError):
            conn.execute("PRAGMA synchronous=OFF")
        return conn

    return connect_unflushed


@pytest.fixture(autouse=True)
def _no_bundled_jobs(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test server runs a2kay's own jobs unless the test asks (`@pytest.mark.bundled_jobs`).

    Bundled jobs run from the package with no copy and no trust (ADR 0080), so every scheduler a test
    starts would find them and spawn real job subprocesses that call back into that same test server:
    the gate then hung near its end, with every worker idle (2026-11-10).
    """
    if request.node.get_closest_marker("bundled_jobs") is not None:
        return
    from a2kay.services.jobs import manifest  # noqa: PLC0415

    empty = tmp_path_factory.mktemp("no-bundled-jobs")
    monkeypatch.setattr(manifest, "bundled_jobs_dir", lambda: empty)
    monkeypatch.setattr(manifest, "pack_jobs_dirs", list)


@pytest.fixture(autouse=True)
def _sse_shutdown_state_is_this_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """No server a test starts inherits a shutdown flag from an earlier test in the same process.

    sse-starlette ends every event stream once a process-wide flag, or the `should_exit` of whichever uvicorn
    server owns the SIGTERM handler, is set: a stream then closes before its first result (2026-11-10).
    """
    from sse_starlette import sse  # noqa: PLC0415

    sse.AppStatus.should_exit = False
    monkeypatch.setattr(sse, "_get_uvicorn_server", lambda: None)
