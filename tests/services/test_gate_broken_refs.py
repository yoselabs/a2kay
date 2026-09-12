"""A new broken ref blocks at the gate, while forward references stay writable.

`broken_ref` is warn-severity inside `validate_entity` on purpose: a wikilink to
an entity that does not exist yet is how notes actually get written, and
`resolve_pending` promotes the edge when the target appears. The invariant Alex
set — zero broken refs in the KB — is about what gets COMMITTED, not about what
may sit in the working tree, so the block belongs at the gate (`admin.sync` and
`a2kay precommit`), one level later than the write.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService, write_baseline

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, ValidationService]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(
        schemas=ontology.schemas,
        ref_resolver=graph,
        baseline_path=layout.dot_a2kay / "validation-baseline.yml",
    )
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
    )
    return router, layout, validation


_README = "Projects/301-ex/README.md"


def _project_with_body(router: EntityRouter, body: str, *, id_: str = "301", slug: str = "ex") -> None:
    asyncio.run(router.create(type_="project", id_=id_, slug=slug, frontmatter={"title": "Ex"}, body=body))


def test_a_forward_reference_is_still_writable(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]], which does not exist yet.")
    assert (layout.vault_root / _README).exists()  # the write is not refused


def test_the_gate_blocks_a_commit_carrying_that_forward_reference(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]], which does not exist yet.")
    violations = validation.gate([_README], vault_root=layout.vault_root)
    assert [v.check for v in violations] == ["broken_ref"]


def test_a_resolvable_link_does_not_block(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="302", slug="target", frontmatter={"title": "Target"}))
    _project_with_body(router, "Depends on [[project/302]].")
    violations = validation.gate([_README], vault_root=layout.vault_root)
    assert violations == []


def test_a_wikilink_inside_a_code_span_is_not_a_ref(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Write the link as `[[type/id|name]]` to bind it.")
    violations = validation.gate([_README], vault_root=layout.vault_root)
    assert violations == []


def test_a_baselined_broken_ref_is_grandfathered(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Illustrative prose about [[wikilinks]] as a convention.")
    assert validation.gate([_README], vault_root=layout.vault_root)  # blocks before seeding
    write_baseline(layout.dot_a2kay / "validation-baseline.yml", {_README: ["broken_ref"]})
    assert validation.gate([_README], vault_root=layout.vault_root) == []


def test_baseline_seeding_records_the_broken_ref(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]].")
    assert "broken_ref" in validation.block_checks(_README, layout.vault_root)
