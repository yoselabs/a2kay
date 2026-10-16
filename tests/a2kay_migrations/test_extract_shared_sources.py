"""The bibliography extraction step of ``a2kay migrate --extract-sources`` (``a2kay_migrations/bibliography.py``).

Driven against a vault made by ``init_vault`` with the numbered test plugin, so the step produces genuine
``source`` entities at the ``Sources/{id}-{slug}.md`` path that plugin declares; a fake ``create`` would prove nothing.

The behaviours a migration gets wrong expensively:

* **dry-run is the default** - this runs against a knowledge base built over years, and must be readable before it is believed;
* **only multiply-cited citations are promoted** - the survey measured 651 of 687 as single-owner, and promoting those
  would be the noise the constitution forbids.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import init_vault
from a2kay_migrations.bibliography import extract_shared_sources
from a2kay_migrations.migrate import migrate_vault
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


class _World:
    def __init__(self, layout: VaultLayout) -> None:
        self.layout = layout
        self.vault = layout.vault_root
        self.said: list[str] = []

    def run(self, *, apply: bool = False, min_owners: int = 2) -> int:
        self.said.clear()
        return extract_shared_sources(self.layout, self.said.append, apply=apply, min_owners=min_owners)

    def cite(self, owner: str, *, title: str, url: str, extra: str = "") -> None:
        p = self.vault / owner / "sources.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"### {title}\n- **URL:** {url}\n{extra}", encoding="utf-8")

    def sources_on_disk(self) -> list[Path]:
        return sorted((self.vault / "Sources").glob("*.md"))


def _world(tmp_path: Path) -> _World:
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="kernel")
    install_plugin(layout, plugin="numbered", force=True)  # numbered declares Sources/{id}-{slug}.md
    return _World(layout)


def _shared(w: _World, url: str = "https://x.test/spec") -> None:
    w.cite("Researches/1-a", title="MCP spec", url=url)
    w.cite("Researches/2-b", title="The MCP specification", url=url)


def test_dry_run_is_the_default_and_writes_nothing(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _shared(w)
    assert w.run() == 0
    assert w.sources_on_disk() == []
    assert any("would create source" in s and "Researches/1-a, Researches/2-b" in s for s in w.said)


def test_apply_creates_the_entity_at_the_declared_path(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _shared(w)
    assert w.run(apply=True) == 1
    (written,) = w.sources_on_disk()
    assert written.name.endswith("-the-mcp-specification.md")
    text = written.read_text(encoding="utf-8")
    assert "type: source" in text
    assert "https://x.test/spec" in text


def test_a_single_owner_citation_is_never_promoted(tmp_path: Path) -> None:
    """651 of 687 real citations look like this. They stay prose."""
    w = _world(tmp_path)
    w.cite("Researches/1-a", title="Solo", url="https://x.test/solo")
    assert w.run(apply=True) == 0
    assert w.sources_on_disk() == []
    assert w.said == []


def test_min_owners_can_be_raised(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _shared(w)
    assert w.run(apply=True, min_owners=3) == 0
    assert w.sources_on_disk() == []


def test_the_bibliographies_are_never_edited(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _shared(w)
    before = (w.vault / "Researches/1-a/sources.md").read_bytes()
    w.run(apply=True)
    assert (w.vault / "Researches/1-a/sources.md").read_bytes() == before


def test_rerunning_does_not_duplicate_and_does_not_abort(tmp_path: Path) -> None:
    """A rerun re-sends the same create under the same explicit id: the create dedupe answers with the entity already promoted."""
    w = _world(tmp_path)
    _shared(w)
    w.run(apply=True)
    (first,) = w.sources_on_disk()
    before = first.read_bytes()

    assert w.run(apply=True) == 0
    assert not any("could not create" in s for s in w.said)
    assert w.sources_on_disk() == [first]
    assert first.read_bytes() == before


def test_a_plain_migrate_never_extracts(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _shared(w)
    migrate_vault(w.layout, w.said.append)
    assert w.sources_on_disk() == []


def test_a_retired_job_copy_is_removed_by_migrate_and_a_fresh_vault_gets_none(tmp_path: Path) -> None:
    w = _world(tmp_path)
    stale = w.layout.jobs_dir / "extract_shared_sources.py"
    assert not stale.exists()
    stale.write_text("# an older a2kay's copy\n", encoding="utf-8")
    migrate_vault(w.layout, w.said.append)
    assert not stale.exists()
    assert any("removed 1 retired job(s)" in s and "extract_shared_sources" in s for s in w.said)
    w.said.clear()
    migrate_vault(w.layout, w.said.append)
    assert not any("retired" in s for s in w.said)
