"""The shared fixtures do what the 48 hand-rolled scaffolds did.

A fixture nothing consumes is dead code, and these land before their call sites are
converted — so this module is what keeps them honest in the meantime.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.sensitivity import FULL
from tests._helpers import run

if TYPE_CHECKING:
    from a2kay.app import Components
    from tests.conftest import Vault


def test_vault_scaffolds_and_loads_the_plugin(vault: Vault) -> None:
    """The default fixture reproduces the block 31 modules copied verbatim."""
    assert (vault.root / ".a2kay" / "ontology" / "project.yml").exists()
    assert "project" in vault.ontology.schemas
    assert vault.instance == "kay-test"
    # `ensure_derived` ran: the graph sidecar is open and answers queries.
    assert vault.graph.all_nodes(visibility=FULL) == []


def test_vault_does_not_make_the_repo_git_ready(vault: Vault) -> None:
    """`.gitignore` is `git_vault`'s job — the plain fixture must not create it.

    Guarding the split: if the default fixture scaffolded git files too, the three
    sync suites would pass for the wrong reason and the distinction would rot.
    """
    assert not (vault.root / ".gitignore").exists()


def test_git_vault_is_committable(git_vault: Vault) -> None:
    """The two files that make a fresh vault's seed commit non-empty."""
    assert (git_vault.root / ".gitignore").exists()
    assert (git_vault.root / ".gitattributes").exists()


@pytest.mark.parametrize("vault", [{"plugin": "kernel"}], indirect=True)
def test_vault_takes_an_indirect_plugin(vault: Vault) -> None:
    """`company` is a `k`-plugin kind; the neutral kernel plugin does not carry it."""
    assert "company" not in vault.ontology.schemas
    assert "person" in vault.ontology.schemas


@pytest.mark.parametrize("vault", [{"instance": "other"}], indirect=True)
def test_vault_takes_an_indirect_instance(vault: Vault) -> None:
    assert vault.instance == "other"


def test_vault_write_and_reindex_round_trip(vault: Vault) -> None:
    """`write` + `reindex` is the loop most consumers of the old scaffold ran."""
    assert vault.graph.all_nodes(visibility=FULL) == []
    vault.write("Projects/0001-alpha/README.md", "---\ntype: project\nid: '0001'\ntitle: Alpha\n---\n\nBody.\n")
    vault.reindex()
    assert [n.type for n in vault.graph.all_nodes(visibility=FULL)] == ["project"]


def test_audit_and_search_open_only_when_asked(vault: Vault) -> None:
    """Both are lazy — that is why they are not eager fields."""
    assert vault._audit is None
    assert vault._search is None
    assert vault.audit is vault.audit  # opened once, then cached
    assert vault.search(build=False) is not None


def test_components_fixture_wires_the_routers(components: Components) -> None:
    """`components` gives the wired graph, not the raw stores."""
    assert len(components.routers) == 6
    assert components.entity_router.audit is components.emitter


def test_run_drives_a_verb(components: Components) -> None:
    """`run` replaces the 28 private `_run` copies."""
    types = run(components.ontology_router.list_types())
    assert [t.name for t in types]
