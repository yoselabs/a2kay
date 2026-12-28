from __future__ import annotations

from typing import TYPE_CHECKING

from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

LEADING = "# why this project exists"
TRAILING = "# the client's own spelling"


def _annotate(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    open_fence, rest = text.split("\n", 1)
    body_fm, body = rest.split("\n---\n", 1)
    lines = [f"{line}  {TRAILING}" if line.startswith("title:") else line for line in body_fm.splitlines()]
    path.write_text(f"{open_fence}\n{LEADING}\n" + "\n".join(lines) + f"\n---\n{body}", encoding="utf-8")


def test_update_preserves_the_authors_comments(vault: Vault) -> None:
    entity, root = vault.entity_router(), vault.root
    run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    path = root / "Projects" / "136-a2kay" / "README.md"
    _annotate(path)

    version = run(entity.read(ref="project/136")).meta.version
    run(entity.update(ref="project/136", version=version, fields={"status": "active"}))

    text = path.read_text()
    assert LEADING in text
    assert TRAILING in text
    assert "status: active" in text
