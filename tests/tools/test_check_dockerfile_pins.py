"""tools/check_dockerfile_pins.py (the blueprint's dockerfile-pins recipe, owned here): every pulled image has a digest."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "check_dockerfile_pins.py"
DIGEST = "@sha256:" + "0" * 64


@pytest.mark.parametrize(
    ("dockerfile", "code"),
    [
        pytest.param(
            f"ARG PY=python:3.12-slim{DIGEST}\nFROM ${{PY}} AS base\nFROM base\n", 0, id="pinned through an ARG, then a stage alias"
        ),
        pytest.param("FROM python:3.12-slim\n", 1, id="a tag alone"),
        pytest.param(
            f"FROM python:3.12-slim{DIGEST}\nRUN --mount=from=ghcr.io/astral-sh/uv:0.13.0,source=/uv,target=/uv uv\n",
            1,
            id="a mount from an unpinned image",
        ),
    ],
)
def test_an_image_without_a_digest_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], dockerfile: str, code: int
) -> None:
    path = tmp_path / "Dockerfile"
    path.write_text(dockerfile)
    assert _run(monkeypatch, str(path)) == code
    capsys.readouterr()


def test_help_prints_usage_and_an_unknown_flag_is_refused(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(monkeypatch, "--help") == 0
    assert "usage: check_dockerfile_pins.py" in capsys.readouterr().out
    assert _run(monkeypatch, "--bogus") == 2  # argparse's usage error


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int | str | None:
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *argv])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    return exited.value.code
