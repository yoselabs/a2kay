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
from tests._helpers import run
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
    run(entity.create(type_="project", id_="136", title="a2kay"))
    path = root / "Projects" / "136-a2kay" / "README.md"
    _annotate(path)

    version = run(entity.read(ref="project/136")).meta.version
    run(entity.update(ref="project/136", version=version, fields={"status": "active"}))

    text = path.read_text()
    assert LEADING in text
    assert TRAILING in text
    assert "status: active" in text
