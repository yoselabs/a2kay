from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs.capability import PROBE_TTL, JobCapability

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("usable", [True, False])
def test_capability_caches_success_and_refusal_per_provider_until_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, usable: bool, ready_model_providers: None
) -> None:
    probes: list[str | None] = []
    clock = [datetime(2026, 12, 29, tzinfo=UTC)]

    def codex(_self: object, *, timeout: float) -> tuple[bool, str]:
        probes.append("codex-cli")
        return usable, "Fictional login status"

    def claude(_self: object, *, timeout: float) -> tuple[bool, str]:
        probes.append("claude-code-cli")
        return usable, "Fictional login status"

    monkeypatch.setattr("any_agent.CodexHarness.login_probe", codex)
    monkeypatch.setattr("any_agent.ClaudeHarness.login_probe", claude)
    capability = JobCapability(tmp_path / "registry.yml", now=lambda: clock[0])
    for _ in range(20):
        assert (capability.refusal("codex-cli") is None) is usable
    assert probes == ["codex-cli"]
    capability.refusal("claude-code-cli")
    assert probes == ["codex-cli", "claude-code-cli"]
    clock[0] += PROBE_TTL - timedelta(seconds=1)
    capability.refusal("codex-cli")
    assert len(probes) == 2
    clock[0] += timedelta(seconds=1)
    capability.refusal("codex-cli")
    assert len(probes) == 3
