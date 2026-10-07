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

from dataclasses import dataclass, field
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
    from pathlib import Path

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


@pytest.fixture(autouse=True)
def _attach_from_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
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
