"""A key the kind does not declare is refused (strict-kind-fields).

An agent could write any frontmatter key and nothing objected, so a key the ontology
does not support looked like data. Every kind now inherits one field from the core
`base` definition, `extra: object`, and every other key must be declared.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationFailedError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService
from tests._helpers import dig, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _entity(v: Vault) -> EntityRouter:
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")


def test_an_unknown_key_is_refused_on_write(tmp_path: Path) -> None:
    entity = _entity(build_vault(tmp_path, plugin="kernel"))

    with pytest.raises(ValidationFailedError, match="undeclared_field") as exc:
        run(entity.create(type_="project", title="Acme", fields={"mood": "cautious"}, body="Notes.\n"))

    assert "mood" in str(exc.value.details)
    assert "leave it out" in str(exc.value.details)
    assert "under `extra`" not in str(exc.value.details)


def test_a_key_under_extra_is_accepted_and_never_an_edge(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="kernel")
    entity = _entity(v)

    created = run(
        entity.create(type_="project", title="Acme", fields={"extra": {"mood": "cautious", "seen": "[[note/x]]"}}, body="Notes.\n")
    )

    assert dig(run(entity.read(ref="project/acme", section="*")).fields, "extra", "mood") == "cautious"
    assert v.graph.outgoing(f"kay://entity/{created.ref}") == []


def test_every_kind_inherits_extra_and_base_is_not_a_kind(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="kernel")

    assert all("extra" in {f.name for f in s.fields} for s in v.ontology.schemas.values())
    assert "base" not in v.ontology.names()


def test_the_inherited_field_is_not_written_into_the_kind(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="kernel")
    v.ontology.upsert(v.ontology.get("note"))

    assert "extra" not in (v.layout.ontology_dir / "note.yml").read_text(encoding="utf-8")


def test_a_server_owned_key_never_reaches_the_check(tmp_path: Path) -> None:
    """The file carries `type`, `id`, `created`, `updated`; the parse lifts them out of the
    fields, so the check has nothing to exempt (entity-is-fields-and-meta D2)."""
    from a2kay.core.files import frontmatter_io  # noqa: PLC0415
    from a2kay.vaultfiles.parse import parse  # noqa: PLC0415

    v = build_vault(tmp_path, plugin="kernel")
    svc = ValidationService(schemas=v.ontology)
    note = v.layout.vault_root / "Notes" / "x.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\ntype: note\nid: x\ntitle: X\ncreated: '2026-10-01'\nupdated: '2026-10-01'\n---\n")
    entity = parse(v.layout.vault_root, "Notes/x.md", frontmatter_io.read(note), v.ontology.schemas)
    assert entity is not None

    result = svc.validate_entity(entity)

    assert [f for f in (*result.warnings, *result.errors) if f.check == "undeclared_field"] == []


def test_the_doctor_reports_a_file_on_disk(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="kernel")
    root = v.layout.vault_root
    (root / "Notes").mkdir()
    (root / "Notes/idea.md").write_text("---\ntype: note\ntitle: Idea\nof: something\n---\nbody\n", encoding="utf-8")
    index_vault(root, v.ontology.schemas, v.graph)
    router = GraphRouter(graph=v.graph, validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph), vault=root)

    (finding,) = [f for f in run(router.doctor()).schema_findings if f.check == "undeclared_field"]

    assert "of" in finding.reason
    assert finding.severity == "block"


def test_a_kind_may_override_an_inherited_field(tmp_path: Path) -> None:
    (tmp_path / "note.yml").write_text(
        "name: note\nid: {type: slug}\nfile_pattern: Notes/{slug}.md\nshape: leaf\nwhen_to_use: A note.\n"
        "fields:\n  - name: extra\n    type: string\n",
        encoding="utf-8",
    )
    store = OntologyStore(dir_=tmp_path)
    store.load()

    (extra,) = [f for f in store.get("note").fields if f.name == "extra"]
    assert extra.type == "string"
