from __future__ import annotations

import asyncio
import contextlib
import functools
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

from a2kay import app
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.vault_format import write_format
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit.middleware import observe_emitters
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

DEFAULT_INSTANCE = "kay-test"

DEFAULT_PLUGIN = NUMBERED


@pytest.fixture
def _close_apps_and_audit_emitters() -> Iterator[None]:
    with (
        contextlib.ExitStack() as resources,
        app.observe_components(lambda c: resources.callback(c.close)),
        observe_emitters(lambda emitter: resources.callback(emitter.close)),
    ):
        yield


@pytest.fixture(autouse=True)
def _a_text_find_meets_a_built_index(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, _close_apps_and_audit_emitters: None
) -> None:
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
        return self.layout.vault_root

    @property
    def audit(self) -> AuditStore:
        if self._audit is None:
            self._audit = AuditStore.open(self.layout.audit_log)
        return self._audit

    def search(self, *, build: bool = True) -> SearchStore:
        if self._search is None:
            store = SearchStore.open(self.layout.search_db)
            if build:
                store.build(self.root, self.ontology.schemas)
            self._search = store
        return self._search

    def validation(self) -> ValidationService:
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
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def reindex(self) -> None:
        index_vault(self.root, self.ontology.schemas, self.graph)

    def close(self) -> None:
        for store in (self._search, self._audit, self.graph):
            if store is not None:
                store.close()


@functools.cache
def _vault_files(plugin: str) -> tuple[tuple[Path, bytes], ...]:
    with tempfile.TemporaryDirectory(prefix="a2kay-fixture-") as root:
        layout = VaultLayout.resolve(DEFAULT_INSTANCE, Path(root) / "vault", Path(root) / "config")
        layout.scaffold_config()
        install_plugin(layout, plugin=plugin)
        write_format(layout.vault_root)
        if plugin != "none":
            install_fixture_kinds(layout.ontology_dir)
        return tuple((p.relative_to(layout.vault_root), p.read_bytes()) for p in layout.vault_root.rglob("*") if p.is_file())


def build_vault(
    tmp_path: Path,
    *,
    instance: str = DEFAULT_INSTANCE,
    plugin: str = DEFAULT_PLUGIN,
    git_files: bool = False,
) -> Vault:
    layout = VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")
    for rel, content in _vault_files(plugin):
        target = layout.vault_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    layout.scaffold_config()
    layout.ensure_derived()
    if git_files:
        layout.ensure_git_files()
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
    return _VaultParams(**(getattr(request, "param", None) or {}))


@pytest.fixture
def vault(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Vault]:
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
    params = _params(request)
    built = build_vault(
        tmp_path, instance=params.get("instance", DEFAULT_INSTANCE), plugin=params.get("plugin", DEFAULT_PLUGIN), git_files=True
    )
    yield built
    built.close()


@pytest.fixture
def components(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Components]:
    params = _params(request)
    built = init_and_build(
        instance=params.get("instance", DEFAULT_INSTANCE),
        vault_root=tmp_path / "vault",
        config_root=tmp_path / "config",
        plugin=params.get("plugin", DEFAULT_PLUGIN),
    )
    yield built
    built.close()


_HF_HOME = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")

_GIT_IDENTITY = Identity("a2kay tests", "tests@a2kay.invalid")


_LOGGED_OUT_CLIS = (("codex", "Not logged in"), ("claude", '{"loggedIn": false}'))


@pytest.fixture(scope="session")
def _refusing_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = refusing_launchctl_bin(tmp_path_factory.mktemp("bin"))
    for cli, answer in _LOGGED_OUT_CLIS:
        _ = (folder / cli).write_text(f"#!/bin/sh\necho '{answer}'\nexit 1\n")
        (folder / cli).chmod(0o755)
    return folder


_KEPT_FROM_THE_SHELL = frozenset({"A2KAY_UPDATE_SNAPSHOT"})


@pytest.fixture(autouse=True)
def _job_process_cap_ignores_the_machine_load(monkeypatch: pytest.MonkeyPatch) -> None:
    from a2kay.services.jobs import runner  # noqa: PLC0415

    monkeypatch.setattr(runner, "_DEFAULT_NPROC", 8192)


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory, _refusing_bin: Path) -> None:
    hermetic_env(monkeypatch, tmp_path_factory.mktemp("home"), _refusing_bin)


def hermetic_env(monkeypatch: pytest.MonkeyPatch, home: Path, refusing_bin: Path) -> None:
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
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path_factory.getbasetemp()))


@pytest.fixture(autouse=True)
def _no_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    from a2kay.services.search import rerank  # noqa: PLC0415

    def same(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", same)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "_warming", set())
    monkeypatch.setattr(rerank, "_warmed", set())
    monkeypatch.setattr(rerank, "_failed", set())


@pytest.fixture(autouse=True)
def _fresh_warm_state() -> Iterator[None]:
    from a2kay.services.search import warm as search_warm  # noqa: PLC0415

    search_warm.reset_state()
    yield
    search_warm.reset_state()


@pytest.fixture(autouse=True)
def _no_embedder(_hermetic_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from a2kay.services.search import embed  # noqa: PLC0415

    monkeypatch.setenv(embed.FAKE_MODELS_ENV, "1")


def pytest_configure(config: pytest.Config) -> None:
    from a2kay.services.search import embed  # noqa: PLC0415

    os.environ[embed.FAKE_MODELS_ENV] = "1"
    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
    sys.dont_write_bytecode = False
    if "PYTEST_DEBUG_TEMPROOT" not in os.environ:
        root = Path(tempfile.gettempdir()) / f"a2kay-pytest-{hashlib.sha1(str(config.rootpath).encode()).hexdigest()[:8]}"  # noqa: S324
        root.mkdir(exist_ok=True)
        os.environ["PYTEST_DEBUG_TEMPROOT"] = str(root)


@pytest.fixture(scope="session", autouse=True)
def _no_disk_flush() -> Iterator[None]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "fsync", lambda _fd: None)
        patch.setattr(sqlite3, "connect", _unflushed_sqlite(sqlite3.connect))
        yield


_SYNCHRONOUS = re.compile(r"\s*PRAGMA\s+synchronous\s*=", re.IGNORECASE)


def _unflushed_sqlite(connect: Callable[..., sqlite3.Connection]) -> Callable[..., sqlite3.Connection]:

    def connect_unflushed(*args: object, **kwargs: object) -> sqlite3.Connection:
        base = kwargs.pop("factory", sqlite3.Connection)
        assert isinstance(base, type)
        assert issubclass(base, sqlite3.Connection)

        class Unflushed(base):
            @override
            def execute(self, sql: str, parameters: SupportsLenAndGetItem[object] | Mapping[str, object] = (), /) -> sqlite3.Cursor:
                return super().execute("PRAGMA synchronous=OFF" if _SYNCHRONOUS.match(sql) else sql, parameters)

        conn = connect(*args, factory=Unflushed, **kwargs)
        with contextlib.suppress(sqlite3.DatabaseError):
            conn.execute("PRAGMA synchronous=OFF")
        return conn

    return connect_unflushed


@pytest.fixture(autouse=True)
def _no_bundled_jobs(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.node.get_closest_marker("bundled_jobs") is not None:
        return
    from a2kay.services.jobs import manifest  # noqa: PLC0415

    empty = tmp_path_factory.mktemp("no-bundled-jobs")
    monkeypatch.setattr(manifest, "bundled_jobs_dir", lambda: empty)
    monkeypatch.setattr(manifest, "pack_jobs_dirs", list)


@pytest.fixture(autouse=True)
def _sse_shutdown_state_is_this_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    from sse_starlette import sse  # noqa: PLC0415

    sse.AppStatus.should_exit = False
    monkeypatch.setattr(sse, "_get_uvicorn_server", lambda: None)


@pytest.fixture
def ready_model_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    def available(_self: object) -> bool:
        return True

    def login(_self: object, *, timeout: float) -> tuple[bool, str]:
        return True, "Fictional logged-in provider"

    for adapter in ("claude_code_cli.ClaudeCodeCliAdapter", "codex_cli.CodexCliAdapter"):
        monkeypatch.setattr(f"any_llm.providers.{adapter}.available", available)
    for harness in ("ClaudeHarness", "CodexHarness"):
        monkeypatch.setattr(f"any_agent.{harness}.login_probe", login)
