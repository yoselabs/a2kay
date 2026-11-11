"""The committed stylesheet is what Tailwind builds from its source (ADR 0078 item 6): ``just ui-css`` rewrites it."""

from __future__ import annotations

import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_UI = _ROOT / "src" / "a2kay" / "ui"
_TAILWIND = _ROOT / "node_modules" / ".bin" / "tailwindcss"


def test_the_committed_stylesheet_is_what_tailwind_builds_from_its_source(tmp_path: Path) -> None:
    assert _TAILWIND.exists(), "Tailwind is not installed: run `just tools` (npm ci)"
    built = tmp_path / "style.css"
    done = subprocess.run(
        [str(_TAILWIND), "-i", str(_UI / "tailwind.css"), "-o", str(built), "--minify"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert built.read_text(encoding="utf-8") == (_UI / "style.css").read_text(encoding="utf-8"), "style.css is stale: run `just ui-css`"
