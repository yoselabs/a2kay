"""A dangling body link is reported, never blocked.

Supersedes an earlier rule. `broken_ref` used to be the sole member of
`GATE_BLOCK`: warn at write time, block at the gate, on the reasoning that zero
broken refs was the bar for the KB itself even if forward references had to stay
writable. The 2026-09-18 decision reframes what a body link IS — frontmatter is
the typed row and the body is a text column, so a `[[link]]` in prose is a
*mention*, and a store does not enforce a foreign key on free text. It is also
what an imported vault is made of: a migrated Obsidian vault carries thousands of
links to notes that were never migrated.

So the gate stops caring and the report keeps caring. `validate_vault` still
names every dangling mention, with its position and suggested targets.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import GATE_BLOCK, ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, ValidationService]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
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


def test_a_forward_reference_is_writable(tmp_path: Path) -> None:
    router, layout, _ = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]], which does not exist yet.")
    assert (layout.vault_root / _README).exists()


def test_the_gate_lets_that_forward_reference_through(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]], which does not exist yet.")
    assert validation.gate([_README], vault_root=layout.vault_root) == []


def test_a_resolvable_link_does_not_block_either(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="302", slug="target", frontmatter={"title": "Target"}))
    _project_with_body(router, "Depends on [[project/302]].")
    assert validation.gate([_README], vault_root=layout.vault_root) == []


def test_an_imported_vault_full_of_dangling_mentions_passes(tmp_path: Path) -> None:
    # The migration case: prose naming a dozen notes that were never brought over.
    router, layout, validation = _setup(tmp_path)
    body = "\n".join(f"See [[never-migrated-{n}]] for context." for n in range(12))
    _project_with_body(router, body)
    assert validation.gate([_README], vault_root=layout.vault_root) == []


def test_a_dangling_mention_is_not_a_block_check_at_all(tmp_path: Path) -> None:
    # Not merely baselined away — it never enters the block set, so seeding a
    # baseline has nothing to grandfather.
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "Depends on [[project/999]].")
    assert "broken_ref" not in validation.block_checks(_README, layout.vault_root)


def test_no_check_blocks_at_the_gate_that_does_not_block_at_write(tmp_path: Path) -> None:
    # GATE_BLOCK existed for exactly one check. With it gone the two levels agree,
    # and a future gate-only check has to argue for itself again.
    assert frozenset() == GATE_BLOCK


def test_the_frontmatter_parse_block_is_untouched(tmp_path: Path) -> None:
    # ALWAYS_BLOCK is a different set and keeps working.
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "fine")
    (layout.vault_root / _README).write_text("---\njust a scalar\n---\nbody\n", encoding="utf-8")
    assert [v.check for v in validation.gate([_README], vault_root=layout.vault_root)] == ["frontmatter_parse"]


def test_malformed_yaml_blocks_the_gate_instead_of_crashing_it(tmp_path: Path) -> None:
    # a2kay-wtj: the load was unguarded, so a ruamel ParserError escaped
    # frontmatter_io and took down `a2kay precommit` on the first bad file.
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "fine")
    (layout.vault_root / _README).write_text("---\ntitle: [unclosed\n---\nbody\n", encoding="utf-8")
    assert [v.check for v in validation.gate([_README], vault_root=layout.vault_root)] == ["frontmatter_parse"]


def test_one_malformed_file_does_not_stop_the_gate_reaching_the_others(tmp_path: Path) -> None:
    router, layout, validation = _setup(tmp_path)
    _project_with_body(router, "fine")
    asyncio.run(router.create(type_="project", id_="303", slug="second", frontmatter={"title": "Second"}))
    (layout.vault_root / _README).write_text("---\ntitle: [unclosed\n---\nbody\n", encoding="utf-8")
    second = "Projects/303-second/README.md"
    (layout.vault_root / second).write_text("---\n\tbad: indent\n---\nbody\n", encoding="utf-8")
    violations = validation.gate([_README, second], vault_root=layout.vault_root)
    assert sorted((v.path, v.check) for v in violations) == [(_README, "frontmatter_parse"), (second, "frontmatter_parse")]
