from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from pytest_bdd.feature import get_feature

from tests.usecases import conftest as usecases


def test_each_checkout_runs_in_its_own_temp_root(tmp_path_factory: pytest.TempPathFactory) -> None:
    owner = next(p for p in tmp_path_factory.getbasetemp().parents if p.name.startswith("pytest-of-"))
    assert owner.parent != Path(tempfile.gettempdir())


@pytest.mark.parametrize(
    ("step", "needs_cli"),
    [
        ('the agent calls "intro"', False),
        ('the result field "warnings" contains "ask the owner"', False),
        ('the owner runs "a2kay find type=project"', True),
        ('the owner files the call "2026-10-06_10-00-00Z" lasting 60 seconds with the transcript:', True),
        ('the owner splits "doc/harbor" into parts:', True),
        ('the agent calls "<command>"', True),
    ],
)
def test_scenario_setup_starts_the_cli_endpoint_only_when_used(
    tmp_path: Path, request: pytest.FixtureRequest, step: str, needs_cli: bool
) -> None:
    (tmp_path / "setup.feature").write_text(f"Feature: Setup\n  Scenario: Select the endpoint\n    Given {step}\n", encoding="utf-8")
    feature = get_feature(str(tmp_path), "setup.feature")
    scenario = feature.scenarios["Select the endpoint"].render({})

    usecases.pytest_bdd_before_scenario(request, scenario)

    assert usecases._runs_a2kay(request) is needs_cli
