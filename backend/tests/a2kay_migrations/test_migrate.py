"""The steps of ``a2kay migrate`` (``a2kay_migrations/migrate.py``): shipped-kind and seed refresh, and the removed-concept list."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.bootstrap.install import kind_digest, read_ledger, seed_digest
from a2kay.core.vault.layout import PROMPT_STUB
from a2kay.core.vault.vault_format import VAULT_FORMAT, read_format, write_format
from a2kay_migrations.migrate import _differences, job_copies, migrate_vault, plan_migration, removed_concepts

if TYPE_CHECKING:
    from a2kay.core.vault.layout import VaultLayout


def _init(tmp_path: Path, *, refresh: list[str] | None = None, dry_run: bool = False) -> tuple[VaultLayout, list[str]]:
    """Make the vault if it is not one yet, then migrate it (or only plan the migration)."""
    said: list[str] = []
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    (plan_migration if dry_run else migrate_vault)(layout, said.append, refresh_ontology=refresh)
    return layout, said


@pytest.mark.parametrize(
    ("kind", "removed", "difference"),
    [
        ("org", "  - name: country\n    type: string\n    required: false\n", "fields.country missing"),
        ("conversation", "    person_names: true\n", "fields.participants.person_names missing"),
    ],
)
def test_a_stale_shipped_copy_the_vault_never_edited_is_refreshed_without_being_asked(
    tmp_path: Path, kind: str, removed: str, difference: str
) -> None:
    layout, _ = _init(tmp_path)
    copy = layout.ontology_dir / f"{kind}.yml"
    shipped = copy.read_text(encoding="utf-8")
    # An older shipped version: the ledger holds its digest, as an init of that version would have written.
    copy.write_text(shipped.replace(removed, ""), encoding="utf-8")
    layout.shipped_ledger.write_text(f"{kind}.yml: {kind_digest(copy)}\n", encoding="utf-8")

    _, said = _init(tmp_path, dry_run=True)
    assert any(f"refreshed ontology/{kind}.yml" in s and difference in s for s in said)
    assert removed not in copy.read_text(encoding="utf-8")

    _init(tmp_path)
    assert copy.read_text(encoding="utf-8") == shipped
    assert read_ledger(layout)[f"{kind}.yml"] == kind_digest(copy)
    _, said = _init(tmp_path)
    assert not [s for s in said if f"{kind}.yml" in s]


def test_a_copy_that_predates_the_ledger_is_kept_and_named(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    org = layout.ontology_dir / "org.yml"
    layout.shipped_ledger.unlink()
    org.write_text(org.read_text(encoding="utf-8").replace("website", "homepage"), encoding="utf-8")
    _, said = _init(tmp_path)
    assert any("kept ontology/org.yml" in s and "fields.homepage not shipped" in s for s in said)
    assert "homepage" in org.read_text(encoding="utf-8")


def test_a_run_interrupted_between_steps_leaves_the_vault_unstamped_and_a_rerun_completes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout, _ = _init(tmp_path)
    org = layout.ontology_dir / "org.yml"
    shipped = org.read_text(encoding="utf-8")
    org.write_text(shipped.replace("  - name: country\n    type: string\n    required: false\n", ""), encoding="utf-8")
    layout.shipped_ledger.write_text(f"org.yml: {kind_digest(org)}\n", encoding="utf-8")
    write_format(layout.vault_root, 1)

    def die(*_args: object, **_kwargs: object) -> None:
        msg = "killed between two files"
        raise RuntimeError(msg)

    with monkeypatch.context() as patched:
        patched.setattr("a2kay_migrations.migrate.migrate_provenance", die)
        with pytest.raises(RuntimeError, match="killed"):
            migrate_vault(layout, lambda _s: None)
    # An early step's edit is on disk; the stamp, the last step, is not: the vault still says it needs migrating.
    assert org.read_text(encoding="utf-8") == shipped
    assert read_format(layout.vault_root) == 1

    said: list[str] = []
    migrate_vault(layout, said.append)
    assert read_format(layout.vault_root) == VAULT_FORMAT
    assert any("vault format 1 ->" in s for s in said)
    again: list[str] = []
    migrate_vault(layout, again.append)
    assert again == []


def test_naming_a_kind_a2kay_does_not_ship_is_said(tmp_path: Path) -> None:
    _init(tmp_path)
    _, said = _init(tmp_path, refresh=["gizmo"])
    assert any("does not ship a kind of that name" in s for s in said)


def test_differences_name_the_dotted_path_and_what_happened() -> None:
    vault = {"name": "x", "fields": {"a": {"type": "string"}, "b": 1}, "extra": 1}
    shipped = {"name": "x", "fields": {"a": {"type": "int"}, "c": 1}}
    assert _differences(vault, shipped) == ["extra not shipped", "fields.a.type changed", "fields.b not shipped", "fields.c missing"]


_OLD_PROMPT = "# copilot\n\nA statement is a claim with a register of packs.\n"


def test_an_unedited_seed_the_ledger_knows_is_refreshed_without_being_asked(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    shipped = layout.prompt_path.read_text(encoding="utf-8")
    # An older stub, as an init of that version recorded it.
    layout.prompt_path.write_text(_OLD_PROMPT, encoding="utf-8")
    layout.shipped_ledger.write_text(f"prompt.md: {seed_digest(_OLD_PROMPT)}\n", encoding="utf-8")

    _, said = _init(tmp_path, dry_run=True)
    assert any("refreshed prompt.md" in s for s in said)
    assert layout.prompt_path.read_text(encoding="utf-8") == _OLD_PROMPT

    _init(tmp_path)
    assert layout.prompt_path.read_text(encoding="utf-8") == shipped
    assert read_ledger(layout)["prompt.md"] == seed_digest(shipped)
    _, said = _init(tmp_path)
    assert not [s for s in said if "prompt.md" in s]


@pytest.mark.parametrize("name", ["constitution.md", "prompt.md"])
def test_an_edited_seed_that_teaches_a_removed_concept_is_named_and_kept(tmp_path: Path, name: str) -> None:
    layout, _ = _init(tmp_path)
    seed = layout.dot_a2kay / name
    seed.write_text("# mine\n\nA statement is a claim with a register of packs.\n", encoding="utf-8")
    for dry_run in (True, False):
        _, said = _init(tmp_path, dry_run=dry_run)
        kept = [s for s in said if f"kept {name}" in s]
        assert kept
        assert "statement" in kept[0]
        assert "pack" in kept[0]
        assert ("--refresh-ontology prompt" in kept[0]) == (name == "prompt.md")
    assert "register of packs" in seed.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["constitution.md", "prompt.md"])
def test_an_edited_seed_with_nothing_stale_is_left_and_not_mentioned(tmp_path: Path, name: str) -> None:
    layout, _ = _init(tmp_path)
    seed = layout.dot_a2kay / name
    seed.write_text("# mine\n\nA house rule about groceries.\n", encoding="utf-8")
    _, said = _init(tmp_path)
    assert not [s for s in said if name in s]
    assert "groceries" in seed.read_text(encoding="utf-8")


def test_naming_a_seed_replaces_an_edited_one(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    shipped = layout.prompt_path.read_text(encoding="utf-8")
    layout.prompt_path.write_text(_OLD_PROMPT, encoding="utf-8")
    _, said = _init(tmp_path, refresh=["prompt"])
    assert not [s for s in said if "does not ship" in s]
    assert layout.prompt_path.read_text(encoding="utf-8") == shipped


def test_a_deleted_seed_is_not_brought_back(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    layout.constitution_path.unlink()
    _init(tmp_path)
    assert not layout.constitution_path.exists()


def test_nothing_init_ships_teaches_a_removed_concept() -> None:
    """Every kind, aspect, seed, job and stub `init` can write states today's design (CONTEXT.md, ADR 0042 and 0043)."""
    shipped = Path(str(files("a2kay.bootstrap")))
    jobs = Path(str(files("a2kay.bundled_jobs")))
    texts = {
        str(p.relative_to(root.parent)): p.read_text(encoding="utf-8")
        for root in (shipped / "core", shipped / "plugins", jobs)
        for p in root.rglob("*")
        if p.suffix in {".yml", ".md", ".py"}
    }
    # import-calls reads the call recorder's own published format, whose key really is `recorded_at`:
    # it names the recorder's file, not a kind this design removed.
    texts.pop("bundled_jobs/import_calls.py")
    assert texts, "found no shipped files"
    texts["prompt.md (stub)"] = PROMPT_STUB
    stale = {name: found for name, text in texts.items() if (found := removed_concepts(text))}
    assert stale == {}


@pytest.mark.parametrize(
    ("text", "removed"),
    [
        ("## statements\n", 1),
        ("a decision's Y-statement", 0),
        ("`corroborated` beats", 1),
        ("lands as `dropped_file` with `status: unlinked`", 1),
        ("a register_item", 1),
        ("a pack ships", 1),
        ("children:\n  decision: 0..n", 1),
        ("decided_by: owner", 1),
        ("a plugin, an observation, an assessment, a list", 0),
        ("a `signal`, a `claims`, probe/p-1, [[artifact/a-1]], type: capture, `company`", 6),
        ("fold a source's confidence signal into the prose; a company's claim", 0),
        ("a `call` with its recorded_at", 1),
        ("a call, a meeting, a chat thread; a tool call", 0),
    ],
)
def test_removed_concepts_names_each_stale_term(text: str, removed: int) -> None:
    assert len(removed_concepts(text)) == removed


def test_a_dry_run_shows_the_diff_of_each_file_it_would_change_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout, _ = _init(tmp_path)
    note = layout.vault_root / "Conversations/2026/10/2026-10-06_10-00-00Z.md"
    note.parent.mkdir(parents=True)
    note.write_text(
        "---\ntype: conversation\ntitle: A\nstarted_at: '2026-10-06T10:00:00Z'\n---\n## Action items\nNone.\n", encoding="utf-8"
    )
    quiet: list[str] = []
    plan_migration(layout, quiet.append)
    assert any(s.startswith("would change Conversations/") for s in quiet)
    assert not any(s.strip() == "-None." for s in quiet)
    monkeypatch.setenv("A2KAY_MIGRATE_DIFF", "1")
    shown: list[str] = []
    plan_migration(layout, shown.append)
    assert any(s.strip() == "-None." for s in shown)
    assert any(s.strip() == "+_(none)_" for s in shown)
    assert note.read_text(encoding="utf-8").endswith("None.\n")


def test_a_note_a_live_server_writes_while_a_dry_run_works_is_not_called_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # a2kay-usu5: the plan diffed the vault as it stood after the copy against the trial,
    # so every file the server wrote in between read as removed.
    from a2kay_migrations import migrate as migrate_module  # noqa: PLC0415 — the seam is this module's own step runner

    layout, _ = _init(tmp_path)
    real_steps = migrate_module.migrate_vault

    def steps_while_the_server_writes(trial: VaultLayout, *args: object, **kwargs: object) -> object:
        (layout.vault_root / "Conversations").mkdir(exist_ok=True)
        (layout.vault_root / "Conversations/arrived-meanwhile.md").write_text("---\ntype: conversation\ntitle: B\n---\n", encoding="utf-8")
        return real_steps(trial, *args, **kwargs)  # pyrefly: ignore[bad-argument-type]

    monkeypatch.setattr(migrate_module, "migrate_vault", steps_while_the_server_writes)
    said: list[str] = []
    plan_migration(layout, said.append)
    assert not any("arrived-meanwhile" in s for s in said)


def test_a_copy_of_every_shipped_job_is_named_and_the_owners_job_is_not(tmp_path: Path) -> None:
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    shipped = ["adopt_inbox", "attribute_calls", "import_calls", "match_evidence", "project_attachment", "read_the_call"]
    shipped.append("write_call_minutes")
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    for name in [*shipped, "my_own_job"]:
        (layout.jobs_dir / f"{name}.py").write_text("", encoding="utf-8")
    assert job_copies(layout) == sorted(f"{name}.py" for name in shipped)
