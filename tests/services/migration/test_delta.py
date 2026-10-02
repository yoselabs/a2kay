"""delta: every in-scope source file gets exactly one state (k-delta-migration D1, D4)."""

from __future__ import annotations

import hashlib
import subprocess
from typing import TYPE_CHECKING

from a2kay.services.migration import delta
from a2kay.services.migration.source_scope import SourceScope
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _put(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def _corpus(tmp_path: Path) -> tuple[Path, str]:
    """A source repo whose baseline commit holds alpha's readme and notes, and beta's readme."""
    root = tmp_path / "k"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _put(root, "Researches/012-alpha/readme.md", "alpha v1")
    _put(root, "Researches/012-alpha/notes.md", "notes")
    _put(root, "People/robin-vale.md", "robin")
    _git(root, "add", "-A")
    _git(root, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "baseline")
    return root, _git(root, "rev-parse", "HEAD").strip()


def test_each_state(tmp_path: Path) -> None:
    root, rev = _corpus(tmp_path)
    _put(root, "Researches/012-alpha/readme.md", "alpha v2")  # edited after the baseline
    _put(root, "Researches/012-alpha/new.md", "new")  # added in a linked folder
    _put(root, "Researches/190-gamma/readme.md", "gamma")  # no linked folder
    _put(root, "Projects/900-private/README.md", "private")
    scope = SourceScope(root, exclude=["Projects/900-*/"])
    linked = {"Researches/012-alpha": None, "People/robin-vale.md": None}
    found = delta.classify(scope, ("Researches", "People", "Projects"), linked=linked, baseline=delta.baseline_tree(root, rev))
    assert found.states == {
        "People/robin-vale.md": "migrated",
        "Projects/900-private/README.md": "excluded",
        "Researches/012-alpha/new.md": "added",
        "Researches/012-alpha/notes.md": "covered",
        "Researches/012-alpha/readme.md": "edited",
        "Researches/190-gamma/readme.md": "unlinked",
    }
    assert found.counts()["Researches"] == {"added": 1, "covered": 1, "edited": 1, "unlinked": 1}


def test_a_migrated_file_with_a_hash_is_compared_with_that_hash(tmp_path: Path) -> None:
    root, rev = _corpus(tmp_path)
    _put(root, "People/robin-vale.md", "robin, rewritten and then migrated by the writer")
    stamped = hashlib.sha256(b"robin, rewritten and then migrated by the writer").hexdigest()
    scope = SourceScope(root)
    found = delta.classify(scope, ("People",), linked={"People/robin-vale.md": stamped}, baseline=delta.baseline_tree(root, rev))
    assert found.states == {"People/robin-vale.md": "migrated"}
    _put(root, "People/robin-vale.md", "edited again")
    found = delta.classify(scope, ("People",), linked={"People/robin-vale.md": stamped}, baseline=delta.baseline_tree(root, rev))
    assert found.states == {"People/robin-vale.md": "edited"}


def test_an_excluded_file_is_never_opened(tmp_path: Path) -> None:
    root, rev = _corpus(tmp_path)
    _put(root, "Projects/900-private/README.md", "private")
    (root / "Projects/900-private/README.md").chmod(0)
    try:
        scope = SourceScope(root, exclude=["Projects/900-*/"])
        found = delta.classify(scope, ("Projects",), linked={"Projects/900-private": None}, baseline=delta.baseline_tree(root, rev))
    finally:
        (root / "Projects/900-private/README.md").chmod(0o644)
    assert found.states == {"Projects/900-private/README.md": "excluded"}


def test_linked_sources_come_from_the_vault(tmp_path: Path) -> None:
    c = init_and_build("delta", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")
    run(c.entity_router.create(type_="research", slug="alpha", frontmatter={"title": "A", "extra": {"k_source": "Researches/012-alpha"}}))
    run(
        c.entity_router.create(
            type_="person", slug="robin", frontmatter={"title": "R", "extra": {"k_source": "People/robin.md", "source_hash": "ab" * 32}}
        )
    )
    assert delta.linked_sources(c.layout.vault_root, c.ontology.schemas) == {
        "Researches/012-alpha": None,
        "People/robin.md": "ab" * 32,
    }
