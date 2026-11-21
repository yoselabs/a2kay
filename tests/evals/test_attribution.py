"""The attribution eval's harness: replaying the engine on one call, and scoring predictions against a key (fast, in the gate).

Every name is fictional. The live capture (``evals/attribution/capture.py``, over a running server) is not run here.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.call_attribution import Known
from evals.attribution.__main__ import main
from evals.attribution.capture import predict
from evals.attribution.score import Bar, load_gold, load_predictions, render, score

if TYPE_CHECKING:
    from pathlib import Path

_KNOWN = [
    Known("project/northwind", "Northwind — Payments Workshop"),
    Known("project/contoso", "Contoso — Rollout", ("Kontoso",)),
    Known("project/zephyr", "Zephyr (internal)"),
    Known("org/fabrikam", "Fabrikam"),
    Known("person/robin-vale", "Robin Vale"),
]

_TRANSCRIPT = """---
calendar: []
---
[00:01] me: hi, this is about Contoso
[00:40] S1: yes, Contoso and the rollout
[01:10] me: Contoso again, and Fabrikam once
[01:30] S1: {filler}
""".format(filler="and so on " * 80)


def _write(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def _candidate(ref: str, *, in_title: bool = False, mentions: int = 0, segments: int = 0) -> dict[str, object]:
    return {"ref": ref, "via": ["title" if in_title else "opening"], "in_title": in_title, "mentions": mentions, "segments": segments}


def test_a_call_is_replayed_without_skipping_what_it_already_links() -> None:
    searched: list[tuple[str, str]] = []

    def search(text: str, kind: str) -> list[str]:
        searched.append((text, kind))
        return ["project/zephyr"] if kind == "project" else []

    got = predict(call="conversation/c1", event_title="Northwind weekly", transcript=_TRANSCRIPT, known=_KNOWN, search=search)
    by_ref = {c["ref"]: c for c in got["candidates"]}
    assert got["transcript"] is True
    assert by_ref["project/northwind"]["in_title"] is True
    assert (by_ref["project/contoso"]["mentions"], by_ref["project/contoso"]["segments"]) == (
        4,
        3,
    )  # "rollout", the tail of its title, names it too
    assert by_ref["project/zephyr"]["via"] == ["search"]
    assert by_ref["org/fabrikam"]["mentions"] == 1
    assert all(len(text) <= 500 for text, _ in searched)  # the job's search cut


def test_a_call_with_no_transcript_still_has_its_title_candidates() -> None:
    got = predict(call="conversation/c2", event_title="Zephyr sync", transcript=None, known=_KNOWN, search=lambda _t, _k: [])
    assert got["transcript"] is False
    assert [c["ref"] for c in got["candidates"]] == ["project/zephyr"]


def test_the_key_takes_the_last_answer_for_a_call(tmp_path: Path) -> None:
    gold = _write(
        tmp_path / "gold.jsonl",
        [
            {"call": "conversation/c1", "projects": ["project/contoso"]},
            {"call": "conversation/c1", "projects": ["project/northwind"]},
            {"call": "conversation/c2", "projects": []},
        ],
    )
    assert load_gold(gold) == {"conversation/c1": {"projects": {"project/northwind"}}, "conversation/c2": {"projects": set()}}


@pytest.fixture
def scored(tmp_path: Path) -> dict[str, Any]:
    gold = _write(
        tmp_path / "gold.jsonl",
        [
            {"call": "conversation/c1", "projects": ["project/northwind"]},  # the title names it
            {"call": "conversation/c2", "projects": ["project/contoso", "project/zephyr"]},  # transcript only
            {"call": "conversation/c3", "projects": []},  # the owner said: no project
            {"call": "conversation/c4", "projects": []},
        ],
    )
    predictions = _write(
        tmp_path / "predictions.jsonl",
        [
            {"call": "conversation/c1", "event_title": "Northwind weekly", "transcript": True,
             "candidates": [_candidate("project/northwind", in_title=True), _candidate("org/fabrikam", mentions=5, segments=3)]},
            {"call": "conversation/c2", "event_title": None, "transcript": True,
             "candidates": [_candidate("project/contoso", mentions=2, segments=2), _candidate("project/zephyr"),
                            _candidate("project/northwind", mentions=4, segments=2)]},
            {"call": "conversation/c3", "event_title": "Contoso", "transcript": False,
             "candidates": [_candidate("project/contoso", in_title=True)]},
            {"call": "conversation/c4", "event_title": None, "transcript": True, "candidates": []},
        ],
    )  # fmt: skip
    return score(load_gold(gold), load_predictions(predictions))


def test_precision_and_recall_are_per_tier_over_call_project_pairs(scored: dict[str, Any]) -> None:
    projects = scored["kinds"]["projects"]
    # strong: northwind on c1 (right), northwind on c2 (wrong), contoso on c3 (wrong); 3 gold pairs.
    assert projects["tiers"]["strong"] == {"predicted": 3, "correct": 1, "precision": pytest.approx(1 / 3), "recall": pytest.approx(1 / 3)}
    # weak: contoso on c2 (right).
    assert projects["tiers"]["weak"] == {"predicted": 1, "correct": 1, "precision": 1.0, "recall": pytest.approx(1 / 3)}
    assert projects["tiers"]["strong+weak"]["recall"] == pytest.approx(2 / 3)


def test_a_missed_project_says_whether_it_was_a_candidate(scored: dict[str, Any]) -> None:
    misses = scored["kinds"]["projects"]["misses"]
    assert misses == {"candidate, tier none": 1, "not a candidate": 0, "call not captured": 0}


def test_the_none_tier_is_per_call_against_the_calls_the_owner_left_empty(scored: dict[str, Any]) -> None:
    # c4 predicted nothing and is empty (right); c3 predicted contoso but is empty.
    none = scored["kinds"]["projects"]["tiers"]["none"]
    assert none == {"predicted": 1, "correct": 1, "precision": 1.0, "recall": 0.5}


def test_only_the_kinds_the_key_labels_are_scored(scored: dict[str, Any]) -> None:
    assert set(scored["kinds"]) == {"projects"}  # fabrikam is no false positive


def test_calls_split_by_whether_the_title_names_a_labelled_project(scored: dict[str, Any]) -> None:
    slices = scored["kinds"]["projects"]["slices"]
    assert (slices["title names it"]["calls"], slices["transcript only"]["calls"], slices["no project"]["calls"]) == (1, 1, 2)
    assert slices["title names it"]["strong"]["recall"] == 1.0
    assert slices["transcript only"]["strong"]["recall"] == 0.0


def test_a_lower_strong_bar_moves_mentions_up_a_tier(tmp_path: Path) -> None:
    gold = load_gold(_write(tmp_path / "g.jsonl", [{"call": "conversation/c2", "projects": ["project/contoso"]}]))
    predictions = load_predictions(
        _write(tmp_path / "p.jsonl", [{"call": "conversation/c2", "event_title": None, "transcript": True,
                                       "candidates": [_candidate("project/contoso", mentions=2, segments=2)]}])
    )  # fmt: skip
    assert score(gold, predictions)["kinds"]["projects"]["tiers"]["strong"]["correct"] == 0
    assert score(gold, predictions, Bar(mentions=2, turns=2))["kinds"]["projects"]["tiers"]["strong"]["correct"] == 1


def test_the_report_states_the_title_bias_beside_the_numbers(scored: dict[str, Any]) -> None:
    text = render(scored)
    assert "calendar title" in text
    assert "| strong |" in text


def test_with_no_key_the_eval_says_skipped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out-dir", str(tmp_path / "out"), "--gold", str(tmp_path / "missing.jsonl")]) == 0
    assert "SKIPPED" in capsys.readouterr().out


def test_saved_predictions_are_scored_again_without_the_vault(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    gold = _write(tmp_path / "gold.jsonl", [{"call": "conversation/c1", "projects": ["project/northwind"]}])
    predictions = _write(
        tmp_path / "predictions.jsonl",
        [
            {
                "call": "conversation/c1",
                "event_title": "Northwind",
                "transcript": True,
                "candidates": [_candidate("project/northwind", in_title=True)],
            }
        ],
    )
    out = tmp_path / "out"
    assert main(["--out-dir", str(out), "--gold", str(gold), "--predictions", str(predictions)]) == 0
    report = json.loads((out / "report.json").read_text())
    assert report["kinds"]["projects"]["tiers"]["strong"]["precision"] == 1.0
    assert (out / "report.md").exists()
    assert "precision" in capsys.readouterr().out
