"""The vault's own settings, `.a2kay/config.yml` (ADR 0042 item 14)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.vault_config import config_path, read_vault_config

if TYPE_CHECKING:
    from pathlib import Path


def _write(vault: Path, text: str) -> None:
    path = config_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_vault_with_no_config_names_no_root(tmp_path: Path) -> None:
    assert read_vault_config(tmp_path).root is None


@pytest.mark.parametrize("text", ["", "# nothing set yet\n", "other_setting: 1\n"])
def test_an_empty_or_unknown_config_names_no_root(tmp_path: Path, text: str) -> None:
    _write(tmp_path, text)

    assert read_vault_config(tmp_path).root_id is None


def test_the_root_is_a_project_and_its_slug(tmp_path: Path) -> None:
    _write(tmp_path, "root: project/harbor-migration\n")

    config = read_vault_config(tmp_path)

    assert (config.root, config.root_id) == ("project/harbor-migration", "harbor-migration")


@pytest.mark.parametrize("text", ["root: harbor\n", "root: research/harbor\n", "root: project/Harbor Migration\n", "- root\n"])
def test_a_root_that_is_not_a_project_slug_is_refused(tmp_path: Path, text: str) -> None:
    _write(tmp_path, text)

    with pytest.raises(InvalidArgumentError):
        read_vault_config(tmp_path)


def test_no_kind_is_skipped_from_embedding_by_default(tmp_path: Path) -> None:
    assert read_vault_config(tmp_path).embed_skip == ()
    _write(tmp_path, "embed_skip:\n")
    assert read_vault_config(tmp_path).embed_skip == ()


def test_embed_skip_lists_kinds(tmp_path: Path) -> None:
    _write(tmp_path, "embed_skip: [inbox, journal]\n")

    assert read_vault_config(tmp_path).embed_skip == ("inbox", "journal")


def test_embed_skip_that_is_not_a_list_of_kinds_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "embed_skip: inbox\n")

    with pytest.raises(InvalidArgumentError, match="embed_skip"):
        read_vault_config(tmp_path)


@pytest.mark.parametrize(
    ("text", "mcp_only"),
    [
        ("", True),
        ("storage: icloud\n", True),
        ("storage: repo\n", False),
        ("agent_access: files\n", False),
        ("storage: repo\nagent_access: mcp\n", True),
    ],
)
def test_agents_reach_the_vault_only_through_mcp_unless_it_lives_in_a_repo_or_says_otherwise(
    tmp_path: Path, text: str, mcp_only: bool
) -> None:
    (tmp_path / ".a2kay").mkdir()
    (tmp_path / ".a2kay" / "config.yml").write_text(text, encoding="utf-8")
    assert read_vault_config(tmp_path).mcp_only is mcp_only


def test_an_unknown_agent_access_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".a2kay").mkdir()
    (tmp_path / ".a2kay" / "config.yml").write_text("agent_access: sometimes\n", encoding="utf-8")
    with pytest.raises(InvalidArgumentError):
        read_vault_config(tmp_path)


@pytest.mark.parametrize(
    ("text", "enforced"),
    [("", False), ("sensitivity:\n", False), ("sensitivity: off\n", False), ("sensitivity: on\n", True), ("sensitivity: true\n", True)],
)
def test_sensitivity_is_enforced_only_when_the_vault_turns_it_on(tmp_path: Path, text: str, enforced: bool) -> None:
    _write(tmp_path, text)

    assert read_vault_config(tmp_path).sensitivity_on is enforced


def test_sensitivity_that_is_neither_on_nor_off_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "sensitivity: sometimes\n")

    with pytest.raises(InvalidArgumentError, match="sensitivity"):
        read_vault_config(tmp_path)
