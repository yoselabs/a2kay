"""Shared pytest fixtures.

This file was three lines and defined nothing until 2026-09-13, while 48 test
modules hand-rolled the same vault scaffold — 45 of them with the first eight
lines byte-identical. The copies had already drifted: one silently added
`ensure_git_files()` and nothing said why (it turned out to be load-bearing, and
now has its own fixture).

Everything here is a2kay's own domain. Nothing in this file is a candidate for
the shelf; the reusable pieces of the suite are elsewhere (see
`docs/design/substrate-audit-2026-09.md`).
"""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from tests._vault import init_and_build, install_fixture_kinds

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from a2kay.app import Components

#: The instance name 56 of 61 call sites already used. It is load-bearing in
#: exactly two assertions (`routers/test_admin_router.py`,
#: `services/test_feedback_store.py`); everywhere else it only picks the derived-data
#: directory segment, which `tmp_path` already makes unique per test.
DEFAULT_INSTANCE = "kay-test"

#: The pack 61 of 75 `install_bootstrap` calls already used.
DEFAULT_PACK = "k"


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
    pack: str = DEFAULT_PACK,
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
    install_bootstrap(layout, pack=pack)
    if pack != "none":
        install_fixture_kinds(layout.ontology_dir)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    return Vault(
        layout=layout,
        ontology=ontology,
        graph=GraphStore.open(layout.graph_db),
        instance=instance,
    )


def _params(request: pytest.FixtureRequest) -> dict[str, Any]:
    """Indirect-parameterization kwargs, or an empty dict.

    Used as `@pytest.mark.parametrize("vault", [{"pack": "kernel"}], indirect=True)`.
    A kwargs dict rather than a bare value because there are three independent axes
    (`pack`, `instance`, `git_files`) and a positional convention would not say which.
    """
    return dict(getattr(request, "param", None) or {})


@pytest.fixture
def vault(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Vault]:
    """A scaffolded `k`-pack vault at `kay-test`, with ontology and graph open.

    Function-scoped, and it has to be: `config_root` derives from `tmp_path`, the
    DuckDB sidecars hold a process-exclusive lock, and most consumers write to the
    vault and reindex — a shared one would leak entities between tests.
    """
    built = build_vault(tmp_path, **_params(request))
    yield built
    built.close()


@pytest.fixture
def git_vault(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Vault]:
    """`vault`, plus the `.gitignore` / `.gitattributes` a git-backed vault needs.

    Separate rather than a flag because `ensure_git_files()` is load-bearing for the
    three suites that use it: those two files are what make the seed `git commit`
    non-empty on a fresh vault, and without them the commit fails on an empty tree.
    """
    built = build_vault(tmp_path, git_files=True, **_params(request))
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
        pack=params.get("pack", DEFAULT_PACK),
    )
    yield built
    built.close()


#: The model cache, read before any test moves HOME: the `model` tests load real weights from it.
_HF_HOME = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")

#: Git settings every test git process runs with, a2kay's own included: no background
#: maintenance, no hooks, no signing, no template, and an identity so a test commit never
#: depends on the machine's. A test that needs git's own defaults (a hook that must run, no
#: identity at all) deletes `GIT_CONFIG_COUNT`.
_GIT_CONFIG: tuple[tuple[str, str], ...] = (
    ("maintenance.auto", "false"),
    ("gc.auto", "0"),
    ("core.hooksPath", "/dev/null"),
    ("commit.gpgSign", "false"),
    ("init.templateDir", ""),
    ("user.name", "a2kay tests"),
    ("user.email", "tests@a2kay.invalid"),
)

#: Variables git honours that would point a test's git at another repository.
_GIT_LEAKS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_CONFIG_PARAMETERS")


@pytest.fixture(scope="session")
def _refusing_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder holding a `launchctl` that refuses, put first on PATH: no test reaches launchd."""
    folder = tmp_path_factory.mktemp("bin")
    fake = folder / "launchctl"
    fake.write_text('#!/bin/sh\necho "launchctl is not available to tests" >&2\nexit 1\n', encoding="utf-8")
    fake.chmod(0o755)
    return folder


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory, _refusing_bin: Path) -> None:
    """Every test runs with its own HOME and config home, git configured by the environment
    alone, no a2kay variable from the shell that started the run, and no real `launchctl`.

    A test that sets one of these itself wins: its own `monkeypatch` runs after this one."""
    for name in [n for n in os.environ if n.startswith("A2KAY_")]:
        monkeypatch.delenv(name)
    for name in _GIT_LEAKS:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("HF_HOME", _HF_HOME)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(len(_GIT_CONFIG)))
    for i, (key, value) in enumerate(_GIT_CONFIG):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{i}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{i}", value)
    monkeypatch.setenv("PATH", f"{_refusing_bin}{os.pathsep}{os.environ.get('PATH', '')}")


@pytest.fixture(autouse=True)
def _attach_from_tmp(_hermetic_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Tests stage files to attach in their tmp folders; the suite allows the tmp root
    (attach-allowlist). A test of the allowlist sets its own ``A2KAY_ATTACH_DIRS``."""
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path_factory.getbasetemp()))


@pytest.fixture(autouse=True)
def _no_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite never loads the cross-encoder (find-fuzzy-tier, reranker-warmup): every passage scores
    alike, so the related tier keeps its fused order. A test that wants an order sets
    its own `rerank.score`; the retrieval eval (`python -m tests.retrieval_eval`) does not
    load this file and runs the real model."""
    from a2kay.services.search import rerank  # noqa: PLC0415 — keep the suite's import graph as it was

    def same(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "score", same)
    # Nor does the warm service load it; and no test inherits another's warm-up claim.
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "_warming", set())


@pytest.fixture(autouse=True)
def _no_vocabulary(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nor does it load the embedding model's vocabulary to count tokens (embed-whole-chunks): a
    test that fakes the embedder gets every chunk under the short limit. A test marked `model`
    runs the real count; a test that wants long chunks sets its own `embed.over_limit`."""
    if request.node.get_closest_marker("model") is not None:
        return
    from a2kay.services.search import embed  # noqa: PLC0415 — keep the suite's import graph as it was

    monkeypatch.setattr(embed, "over_limit", lambda texts: [False] * len(texts))


def _fake_vector(text: str) -> list[float]:
    """A unit vector that depends only on ``text``: the same text always lands in the same place."""
    from a2kay.services.search import embed  # noqa: PLC0415 — keep the suite's import graph as it was

    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [digest[i % len(digest)] - 127.5 for i in range(embed.EMBED_DIM)]
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]


@pytest.fixture(autouse=True)
def _no_embedder(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nor does it load the embedding model: a vector is a hash of its text, so a search that
    embeds runs and ranks by its words. A test marked `model` embeds for real; a test that
    wants other vectors sets its own."""
    if request.node.get_closest_marker("model") is not None:
        return
    from a2kay.services.search import embed  # noqa: PLC0415 — keep the suite's import graph as it was

    def documents(texts: list[str]) -> list[list[float]]:
        return [_fake_vector(t) for t in texts]

    monkeypatch.setattr(embed, "embed_documents", documents)
    monkeypatch.setattr(embed, "embed_long_documents", documents)
    monkeypatch.setattr(embed, "embed_query", _fake_vector)
