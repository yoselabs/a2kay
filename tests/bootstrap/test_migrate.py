"""The shipped-kind refresh step of ``a2kay init`` (``bootstrap/migrate.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import init_vault
from a2kay.bootstrap.install import kind_digest, read_ledger
from a2kay.bootstrap.migrate import _differences

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _init(tmp_path: Path, *, refresh: list[str] | None = None, dry_run: bool = False) -> tuple[VaultLayout, list[str]]:
    said: list[str] = []
    layout = init_vault(
        "kay-test",
        vault_root=tmp_path / "vault",
        config_root=tmp_path / "config",
        report=said.append,
        refresh_ontology=refresh,
        dry_run=dry_run,
    )
    return layout, said


def test_a_stale_shipped_copy_the_vault_never_edited_is_refreshed_without_being_asked(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    company = layout.ontology_dir / "company.yml"
    shipped = company.read_text(encoding="utf-8")
    # An older shipped version: the ledger holds its digest, as an init of that version would have written.
    company.write_text(shipped.replace("  - name: country\n    type: string\n    required: false\n", ""), encoding="utf-8")
    layout.shipped_ledger.write_text(f"company.yml: {kind_digest(company)}\n", encoding="utf-8")

    _, said = _init(tmp_path, dry_run=True)
    assert any("refreshed ontology/company.yml" in s and "fields.country missing" in s for s in said)
    assert "country" not in company.read_text(encoding="utf-8")

    _init(tmp_path)
    assert company.read_text(encoding="utf-8") == shipped
    assert read_ledger(layout)["company.yml"] == kind_digest(company)
    _, said = _init(tmp_path)
    assert not [s for s in said if "company.yml" in s]


def test_a_copy_that_predates_the_ledger_is_kept_and_named(tmp_path: Path) -> None:
    layout, _ = _init(tmp_path)
    company = layout.ontology_dir / "company.yml"
    layout.shipped_ledger.unlink()
    company.write_text(company.read_text(encoding="utf-8").replace("website", "homepage"), encoding="utf-8")
    _, said = _init(tmp_path)
    assert any("kept ontology/company.yml" in s and "fields.homepage not shipped" in s for s in said)
    assert "homepage" in company.read_text(encoding="utf-8")


def test_naming_a_kind_a2kay_does_not_ship_is_said(tmp_path: Path) -> None:
    _init(tmp_path)
    _, said = _init(tmp_path, refresh=["gizmo"])
    assert any("does not ship a kind of that name" in s for s in said)


def test_differences_name_the_dotted_path_and_what_happened() -> None:
    vault = {"name": "x", "fields": {"a": {"type": "string"}, "b": 1}, "extra": 1}
    shipped = {"name": "x", "fields": {"a": {"type": "int"}, "c": 1}}
    assert _differences(vault, shipped) == ["extra not shipped", "fields.a.type changed", "fields.b not shipped", "fields.c missing"]
