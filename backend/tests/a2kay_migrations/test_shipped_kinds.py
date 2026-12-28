"""The table of every shipped version of each kind file (``a2kay_migrations/ontology/shipped_kinds.py``, ADR 0088)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.bootstrap.install import kind_digest, shipped_ontology
from a2kay_migrations.migrate import migrate_vault
from a2kay_migrations.ontology.shipped_kinds import TABLE, was_shipped

if TYPE_CHECKING:
    from a2kay.core.vault.layout import VaultLayout

_FIXTURES = Path(__file__).resolve().parents[1] / "usecases" / "fixtures" / "kinds_at_format_12"


def test_the_table_holds_the_current_version_of_every_shipped_kind_file() -> None:
    """Fails when a kind file changed and ``uv run python tools/shipped_kind_history/shipped_kind_history.py`` was not run."""
    missing = [name for name, path in shipped_ontology(["kernel"]).items() if not was_shipped(name, kind_digest(path))]
    assert missing == [], f"run tools/shipped_kind_history/shipped_kind_history.py: the table lacks the current {missing}"


def test_the_table_ends_with_the_current_version() -> None:
    for name, path in shipped_ontology(["kernel"]).items():
        assert TABLE[name][-1] == kind_digest(path), name


@pytest.mark.parametrize("name", ["conversation", "record", "ask"])
def test_the_format_12_copy_is_a_shipped_version_and_is_not_the_current_one(name: str) -> None:
    old = kind_digest(_FIXTURES / f"{name}.yml")
    assert was_shipped(f"{name}.yml", old)
    assert old != kind_digest(shipped_ontology(["kernel"])[f"{name}.yml"])


def test_a_digest_that_was_never_shipped_is_not_a_shipped_version() -> None:
    assert not was_shipped("conversation.yml", "0" * 64)
    assert not was_shipped("conversation.yml", None)
    assert not was_shipped("no-such-kind.yml", kind_digest(_FIXTURES / "record.yml"))


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_every_kind_file_that_was_a_past_shipped_version_is_refreshed_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    for name in ("conversation", "record", "ask"):
        (layout.ontology_dir / f"{name}.yml").write_text((_FIXTURES / f"{name}.yml").read_text(encoding="utf-8"), encoding="utf-8")
    layout.shipped_ledger.unlink(missing_ok=True)
    said: list[str] = []
    assert migrate_vault(layout, said.append) == []
    assert {s.split()[1] for s in said if s.startswith("refreshed ontology/")} == {
        "ontology/conversation.yml",
        "ontology/record.yml",
        "ontology/ask.yml",
    }
    shipped = shipped_ontology(["kernel"])
    for name in ("conversation", "record", "ask"):
        assert kind_digest(layout.ontology_dir / f"{name}.yml") == kind_digest(shipped[f"{name}.yml"])
    again: list[str] = []
    assert migrate_vault(layout, again.append) == []
    assert again == []
