"""tools/gate_state.py (the shelf's gate-state recipe, copied verbatim): its contract is the shelf's.

a2kay checks only that the copy runs as a script: `--help` prints its usage and changes nothing,
and an unknown flag is refused.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "gate_state.py"


def test_help_prints_usage_and_an_unknown_flag_is_refused(tmp_path: Path) -> None:
    shown = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True, cwd=tmp_path, check=False)
    assert shown.returncode == 0
    assert "usage: gate_state.py" in shown.stdout
    assert list(tmp_path.iterdir()) == []  # nothing written

    refused = subprocess.run([sys.executable, "-I", str(SCRIPT), "--bogus"], capture_output=True, text=True, cwd=tmp_path, check=False)
    assert refused.returncode == 2
