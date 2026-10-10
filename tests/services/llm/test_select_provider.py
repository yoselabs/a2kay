"""a2kay provider selection over anyllm — registry policy + error translation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import NoProviderError
from a2kay.services.llm import select_provider

if TYPE_CHECKING:
    from pathlib import Path


def test_select_provider_default_is_claude_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # no registry → default provider; force it "available" (the suite's hermetic env reports it unavailable)
    monkeypatch.setattr("anyllm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    adapter = select_provider(tmp_path / "registry.yml")
    assert adapter.name == "claude-code-cli"


def test_select_provider_unknown_translates_to_no_provider(tmp_path: Path) -> None:
    reg = tmp_path / "registry.yml"
    reg.write_text("llm:\n  provider: made-up\n", encoding="utf-8")
    # anyllm raises AnyLLMError; a2kay translates it to its typed NoProviderError.
    with pytest.raises(NoProviderError):
        select_provider(reg)


def test_select_provider_unavailable_translates_to_no_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("anyllm.providers.claude_code_cli.shutil.which", lambda _n: None)
    with pytest.raises(NoProviderError):
        select_provider(tmp_path / "registry.yml")
