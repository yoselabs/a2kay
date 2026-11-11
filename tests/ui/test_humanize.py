"""The UI's plain words for names, times and spans (``ui/humanize.js``): ``started_at`` reads "Started", a timestamp reads
"last month" with its UTC time on hover, 2520 seconds reads "42 min". Driven under node, one call for every case."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

_UI = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "ui"
_NOW = "2026-11-11T12:00:00Z"
_DRIVER = f"""
import * as h from {json.dumps((_UI / "humanize.js").as_uri())};
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
process.stdout.write(JSON.stringify(JSON.parse(raw).map(([fn, ...args]) => h[fn](...args))));
"""

# (function, arguments) -> what it says.
CASES: list[tuple[list[Any], Any]] = [
    # Relative time: minutes and hours inside today, then days, weeks, months, years; the future mirrors the past.
    (["ago", "2026-11-11T11:59:30Z", _NOW], "just now"),
    (["ago", "2026-11-11T11:30:00Z", _NOW], "30 min ago"),
    (["ago", "2026-11-11T08:00:00Z", _NOW], "4 h ago"),
    (["ago", "2026-11-11", _NOW], "today"),
    (["ago", "2026-11-10", _NOW], "yesterday"),
    (["ago", "2026-11-08", _NOW], "3 days ago"),
    (["ago", "2026-11-01", _NOW], "last week"),
    (["ago", "2026-10-20", _NOW], "3 weeks ago"),
    (["ago", "2026-10-06T10:00:00Z", _NOW], "last month"),
    (["ago", "2026-08-01", _NOW], "3 months ago"),
    (["ago", "2025-12-01", _NOW], "11 months ago"),
    (["ago", "2025-06-01", _NOW], "last year"),
    (["ago", "2023-11-11", _NOW], "3 years ago"),
    (["ago", "2026-11-12", _NOW], "tomorrow"),
    (["ago", "2026-11-15", _NOW], "in 4 days"),
    (["ago", "2026-11-20", _NOW], "next week"),
    (["ago", "2026-12-01", _NOW], "in 3 weeks"),
    (["ago", "2027-01-15", _NOW], "in 2 months"),
    # The exact time shown on hover is always UTC.
    (["utc", "2026-10-06T10:00:00Z"], "2026-10-06 10:00 UTC"),
    (["utc", "2026-10-06T10:00:00+02:00"], "2026-10-06 08:00 UTC"),
    (["utc", "2026-10-10"], "2026-10-10"),
    # A span of days: how long something has waited or is overdue.
    (["span", 1], "1 day"),
    (["span", 5], "5 days"),
    (["span", 14], "2 weeks"),
    (["span", 36], "5 weeks"),
    (["span", 75], "2 months"),
    (["span", 400], "1 year"),
    (["span", 800], "2 years"),
    (["duration", 45], "45 s"),
    (["duration", 2520], "42 min"),
    (["duration", 4200], "1 h 10 min"),
    (["duration", 7200], "2 h"),
    # Names: the underscore is a space, a trailing `_at` and a unit suffix are noise.
    (["label", "started_at"], "Started"),
    (["label", "duration_sec"], "Duration"),
    (["label", "owed_by"], "Owed by"),
    (["label", "people"], "People"),
    (["label", "line_key"], "Line key"),
    # A field as the page shows it: label, words, and the UTC time on hover.
    (
        ["fieldView", "started_at", "2026-10-06T10:00:00Z", _NOW],
        {"label": "Started", "text": "last month", "title": "2026-10-06 10:00 UTC", "kind": "time", "value": "2026-10-06T10:00:00Z"},
    ),
    (["fieldView", "duration_sec", 2520, _NOW], {"label": "Duration", "text": "42 min", "kind": "duration"}),
    (["fieldView", "medium", "call", _NOW], {"label": "Medium", "text": "call", "kind": "text"}),
    (["fieldView", "people", [{"ref": "person/robin-vale", "title": "Robin Vale"}], _NOW], {"label": "People", "kind": "raw"}),
    (["isTimestamp", "2026-10-06T10:00:00Z"], True),
    (["isTimestamp", "2026-10-06"], True),
    (["isTimestamp", "call"], False),
    (["isTimestamp", "2026-10-06 and more"], False),
]


@pytest.fixture(scope="module")
def answers() -> list[Any]:
    node = shutil.which("node")
    assert node, "node is pinned in mise.toml and the gate's dclint step needs it too"
    cmd = [node, "--input-type=module", "-e", _DRIVER]
    done = subprocess.run(cmd, input=json.dumps([c for c, _ in CASES]), capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    out: list[Any] = json.loads(done.stdout)
    return out


@pytest.mark.parametrize("index", range(len(CASES)), ids=lambda i: " ".join(str(a) for a in CASES[i][0])[:60])
def test_it_says_it_in_plain_words(answers: list[Any], index: int) -> None:
    assert answers[index] == CASES[index][1]
