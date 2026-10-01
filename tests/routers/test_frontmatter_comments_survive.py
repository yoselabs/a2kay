"""A comment a human wrote in their own frontmatter survives every write.

``core/frontmatter_io.py:92-97`` returns ruamel's ``CommentedMap`` un-copied for
exactly this reason: it is the only thing carrying the user's comments through to
``dump``. Five write paths then spread it into a plain dict, which drops the
leading document comment and every per-key trailing comment before the write.

The fix routes each site's final ``Document`` through ``yaml_merge.merge_into``,
the same call ``services/ontology_store.py:196`` already uses to keep comments in
the ontology ``.yml`` files. The payload stays the COMPLETE mapping each site
already builds — ``existing`` donates comments and nothing else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import latest, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

LEADING = "# why this project exists"
TRAILING = "# the client's own spelling"


def _router(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    return entity, v.layout.vault_root


def _annotate(path: Path) -> None:
    """Put a leading comment and a per-key trailing comment into the file's frontmatter."""
    text = path.read_text()
    open_fence, rest = text.split("\n", 1)
    body_fm, body = rest.split("\n---\n", 1)
    lines = [f"{line}  {TRAILING}" if line.startswith("title:") else line for line in body_fm.splitlines()]
    path.write_text(f"{open_fence}\n{LEADING}\n" + "\n".join(lines) + f"\n---\n{body}")


def test_update_preserves_the_authors_comments(tmp_path: Path) -> None:
    entity, root = _router(tmp_path)
    out = run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    path = root / out.path
    _annotate(path)

    run(entity.update(type_="project", id_="136", version=latest(entity, "project", "136"), frontmatter={"status": "active"}))

    text = path.read_text()
    assert LEADING in text
    assert TRAILING in text
    assert "status: active" in text


def test_create_preserves_the_templates_comments(tmp_path: Path) -> None:
    """The fifth site: a comment a human wrote in a TEMPLATE reaches every entity
    made from it, which is the point of writing it there."""
    entity, root = _router(tmp_path)
    schema = entity._ontology.schemas["project"]
    assert schema.template, "this test needs a templated type"
    tpl = root / ".a2kay" / "templates" / schema.template
    tpl.write_text(f"---\n{LEADING}\nstatus: draft  {TRAILING}\n---\n")

    out = run(entity.create(type_="project", id_="137", slug="second", frontmatter={"title": "Second"}))

    text = (root / out.path).read_text()
    assert LEADING in text
    assert TRAILING in text
