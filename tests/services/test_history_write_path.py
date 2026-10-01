"""Every vault write is one commit of what it touched (server-owned-history D1, D4, D6).

Driven through the real verbs over a vault that is a git repository — the wiring
``build_components`` gives serve and the CLI.
"""

from __future__ import annotations

import asyncio
import subprocess
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.cli.migration_writer import write_manifest
from a2kay.services.migration.manifest import Entry, Manifest, source_hash
from tests._helpers import latest
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _components(tmp_path: Path, name: str) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build(name, vault_root=vault, config_root=tmp_path / "config")
    # Bootstrap scaffolding is the owner's to commit; start each test from a clean tree.
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    return c


def _head(c: Components) -> str:
    return _git(c.layout.vault_root, "rev-parse", "HEAD").strip()


def _files(c: Components, rev: str = "HEAD") -> list[str]:
    return sorted(_git(c.layout.vault_root, "show", "--no-renames", "--name-only", "--format=", rev).split())


def _trailers(c: Components, rev: str = "HEAD") -> str:
    return _git(c.layout.vault_root, "show", "-s", "--format=%s%n%(trailers:only,unfold)", rev)


def _clean(c: Components) -> bool:
    return _git(c.layout.vault_root, "status", "--porcelain") == ""


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_a_create_is_one_commit_naming_the_entity_principal_and_trace(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-create")
    before = _head(c)

    run(c.entity_router.create(type_="person", id_="robin-vale", frontmatter={"title": "Robin Vale"}))

    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    assert any(f.endswith(".md") and "robin-vale" in f for f in _files(c))
    trailers = _trailers(c)
    assert trailers.startswith("entity.create person/robin-vale")
    assert "A2kay-Entity: kay://entity/person/robin-vale" in trailers
    assert "A2kay-Principal: cli" in trailers
    trace = c.audit.query(verb="entity.create")[0].trace_id
    assert f"A2kay-Trace: {trace}" in trailers
    assert _clean(c)


def test_an_unrelated_dirty_file_stays_out_of_a_verb_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-unrelated")
    (c.layout.vault_root / "scratch.txt").write_text("mine\n", encoding="utf-8")

    run(c.entity_router.create(type_="person", id_="8", slug="sam-okoro", frontmatter={"title": "Sam Okoro"}))

    assert "scratch.txt" not in _files(c)
    assert "scratch.txt" in _git(c.layout.vault_root, "status", "--porcelain")


def test_an_update_commits_and_a_no_op_update_does_not(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-update")
    run(c.entity_router.create(type_="person", id_="9", slug="robin", frontmatter={"title": "Robin"}))
    created = _head(c)

    run(
        c.entity_router.update(type_="person", id_="9", version=latest(c.entity_router, "person", "9"), frontmatter={"title": "Robin Vale"})
    )
    updated = _head(c)
    run(
        c.entity_router.update(type_="person", id_="9", version=latest(c.entity_router, "person", "9"), frontmatter={"title": "Robin Vale"})
    )

    assert updated != created
    assert _head(c) == updated
    assert _trailers(c).startswith("entity.update person/9")


def test_a_create_with_an_attachment_is_one_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-attach")
    before = _head(c)
    card = tmp_path / "card.txt"
    card.write_text("Robin Vale, Acme\n", encoding="utf-8")

    run(c.entity_router.create(type_="person", id_="10", slug="acme-contact", frontmatter={"title": "Acme contact"}, file_path=str(card)))

    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    assert any(f.endswith("card.txt") for f in _files(c))
    assert _clean(c)


def test_a_move_records_both_paths_and_the_relocation(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-move")
    run(c.entity_router.create(type_="project", id_="11", slug="acme", frontmatter={"title": "Acme"}))
    run(c.entity_router.create(type_="project", id_="12", slug="fabrikam", frontmatter={"title": "Fabrikam"}))
    made = run(c.entity_router.create(type_="decision", slug="pick-a-vendor", parent="project/11", frontmatter={"title": "Pick a vendor"}))

    moved = run(c.entity_router.move(type_="decision", id_=made.id, new_parent="project/12"))

    assert _files(c) == sorted([moved.old_path, moved.new_path])
    assert f"A2kay-Path: {moved.old_path} -> {moved.new_path}" in _trailers(c)
    assert _clean(c)


def test_a_container_move_carries_its_children_in_one_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-move-container")
    # A slug-named kind under the kernel pack: its id is its name.
    run(c.entity_router.create(type_="project", id_="acme", frontmatter={"title": "Acme"}))
    run(c.entity_router.create(type_="project", id_="fabrikam", frontmatter={"title": "Fabrikam"}))
    brief = tmp_path / "brief.txt"
    brief.write_text("Fabrikam brief\n", encoding="utf-8")
    register = run(
        c.entity_router.create(
            type_="register", slug="discovery", parent="project/acme", frontmatter={"title": "Discovery"}, file_path=str(brief)
        )
    )
    before = _head(c)

    run(c.entity_router.move(type_="register", id_=register.id, new_parent="project/fabrikam"))

    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    assert _clean(c)
    staged = [f for f in _git(c.layout.vault_root, "ls-files").split() if "/registers/" in f]
    assert staged and all("fabrikam" in f for f in staged)
    assert any(f.endswith("brief.txt") for f in staged)


def test_a_delete_commits_the_removal(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-delete")
    run(c.entity_router.create(type_="person", id_="13", slug="gone", frontmatter={"title": "Gone"}))
    path = next(f for f in _files(c) if f.endswith(".md"))

    run(c.entity_router.delete(type_="person", id_="13"))

    status = _git(c.layout.vault_root, "show", "--name-status", "--format=", "HEAD")
    assert status.startswith("D") and path in status
    assert "A2kay-Entity: kay://entity/person/13" in _trailers(c)
    assert _git(c.layout.vault_root, "log", "--all", "--format=%H", "--", path).count("\n") == 2
    assert _clean(c)


def test_feedback_is_committed(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-feedback")

    result = run(c.meta_router.feedback(situation="reading Acme", friction="slow", kind="ux"))

    assert _files(c) == [result.path]
    assert _trailers(c).startswith("meta.feedback")


def test_an_ontology_edit_is_committed(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-ontology")

    run(
        c.ontology_router.register(
            definition={
                "name": "vendor",
                "when_to_use": "A company that sells to Acme.",
                "file_pattern": "Vendors/{slug}.md",
                "fields": [{"name": "title", "type": "string"}],
            }
        )
    )

    assert _files(c) == [".a2kay/ontology/vendor.yml"]
    assert _trailers(c).startswith("ontology.register")
    assert _clean(c)


def _note_entry(slug: str, *, kind: str = "note") -> Entry:
    return Entry(
        source_path=f"Inbox/{slug}.md",
        source_hash=source_hash(slug.encode("utf-8")),
        target_kind=kind,
        id=None,
        frontmatter={"title": slug.title(), "slug": slug},
        clean_body=f"About {slug}.",
        relations=[],
        action="create",
    )


def _migrate(c: Components, tmp_path: Path, entries: list[Entry]) -> Any:
    manifest = Manifest(tmp_path / "manifest")
    for entry in entries:
        manifest.write_entry(entry)

    async def go() -> Any:
        async with c.write_scope.batch("migration: manifest", principal="cli"):
            return await write_manifest(manifest, c.entity_router, c.layout.vault_root, c.ontology.schemas)

    return run(go())


def test_a_migration_run_is_one_commit(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-migrate")
    before = _head(c)

    _migrate(c, tmp_path, [_note_entry("acme"), _note_entry("fabrikam"), _note_entry("robin")])

    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    assert len([f for f in _files(c) if f.startswith("Notes/")]) == 3
    assert _trailers(c).startswith("migration: manifest")
    assert "A2kay-Principal: cli" in _trailers(c)


def test_a_migration_failing_at_entry_2_still_commits_entry_1(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-migrate-fail")
    before = _head(c)

    with pytest.raises(Exception):  # noqa: B017 — any refusal of entry 2 will do
        _migrate(c, tmp_path, [_note_entry("acme"), _note_entry("broken", kind="no_such_kind"), _note_entry("robin")])

    assert _git(c.layout.vault_root, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
    assert [f for f in _files(c) if f.startswith("Notes/")] == ["Notes/acme.md"]


def test_the_validation_baseline_is_committed(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-baseline")

    result = run(c.admin_router.baseline_validation())

    assert _files(c) == [result.path]


def test_a_deleted_entity_leaves_disk_and_stays_in_history(tmp_path: Path) -> None:
    c = _components(tmp_path, "hist-delete-attachments")
    vault = c.layout.vault_root
    card = tmp_path / "card.txt"
    card.write_text("Robin Vale, Acme\n", encoding="utf-8")
    run(c.entity_router.create(type_="person", id_="20", slug="robin", frontmatter={"title": "Robin"}, file_path=str(card)))
    note = next(f for f in _files(c) if f.endswith(".md"))
    tracked_card = next(f for f in _git(vault, "ls-files").split() if f.endswith("card.txt"))
    before = _git(vault, "rev-parse", "HEAD").strip()

    run(c.entity_router.delete(type_="person", id_="20"))

    removed = _git(vault, "show", "--no-renames", "--name-status", "--format=", "HEAD").split("\n")
    assert f"D\t{note}" in removed
    assert f"D\t{tracked_card}" in removed
    assert not (vault / note).exists()
    assert not (vault / tracked_card).parent.exists()
    assert not (vault / ".a2kay" / "trash").exists()
    assert _git(vault, "show", f"{before}:{tracked_card}") == "Robin Vale, Acme\n"
    assert _clean(c)
