# ruff: noqa: INP001, SLF001 — a script that reuses the contract script's own helper
"""Throwaway (a2kay-m41t): print the OpenAPI document of the three verbs over a throwaway vault."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "tools" / "contract")]

import contract  # noqa: E402
import emit  # noqa: E402

from a2kay.mcp.server import _descriptors_for  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        components = contract._open(Path(tmp))
        sys.stdout.write(emit.dumps(emit.build_spec(_descriptors_for(components, "api"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
