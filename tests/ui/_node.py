"""Run one of the UI's modules under node, no DOM: the UI's logic is plain functions, so a test imports the module and
maps a JS expression over a list of inputs in one process (node is pinned in ``mise.toml``; the gate's dclint needs it too)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

UI = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "ui"


def js_map(module: str, expression: str, inputs: list[Any]) -> list[Any]:
    """``inputs`` through ``expression`` (JS over ``m``, the module ``ui/<module>``, and ``x``, one input), one answer each."""
    node = shutil.which("node")
    assert node, "node is pinned in mise.toml and the gate's dclint step needs it too"
    driver = f"""
import * as m from {json.dumps((UI / module).as_uri())};
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
process.stdout.write(JSON.stringify(JSON.parse(raw).map((x) => ({expression}))));
"""
    done = subprocess.run(
        [node, "--input-type=module", "-e", driver], input=json.dumps(inputs), capture_output=True, text=True, check=False, timeout=60
    )
    assert done.returncode == 0, done.stderr
    answers: list[Any] = json.loads(done.stdout)
    return answers
