"""`tools/check_dockerfile_pins.py` (the shelf's blueprint recipe): an image pulled by tag alone is refused.

The script runs under the host's python3, so it is driven here as a subprocess, against
Dockerfiles under `tmp_path`.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "tools" / "check_dockerfile_pins.py"
_DIGEST = "sha256:" + "0" * 64


def _check(*argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *argv], capture_output=True, text=True, check=False, timeout=30)


def test_help_explains_the_check_and_changes_nothing() -> None:
    run = _check("--help")
    assert run.returncode == 0
    assert "--context" in run.stdout


def test_an_image_pulled_by_tag_alone_is_refused_and_a_digest_passes(tmp_path: Path) -> None:
    tagged = tmp_path / "tagged.Dockerfile"
    tagged.write_text("FROM python:3.12-slim\n", encoding="utf-8")
    pinned = tmp_path / "pinned.Dockerfile"
    pinned.write_text(f"FROM python:3.12-slim@{_DIGEST}\n", encoding="utf-8")

    assert _check(str(tagged)).returncode != 0
    assert _check(str(pinned)).returncode == 0
