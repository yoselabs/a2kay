"""Precision and recall of the call-attribution engine per evidence tier, against an answer key (a2kay-cc0s.1).

Pure: a key and saved predictions in, numbers out; no vault, no model.

- **The key** is JSON lines, ``{"call": ref, "projects": [refs], "companies": [...], "people": [...]}``. Only the
  fields a line has are labelled for that call: a call with ``projects`` only scores no company or person. An empty
  list is an answer (the owner said: none). A call listed twice keeps its last line.
- **Predictions** are what ``capture`` wrote: per call, every candidate with its raw evidence (title hit, mentions,
  distinct turns). The tier is computed here, through the engine's own ``call_evidence.tier``, so a different strong
  bar is a re-score, not a re-capture.

The unit is a (call, target) pair, for the calls and kinds the key labels:

- ``strong`` and ``weak``: precision = right pairs at that tier / pairs at that tier; recall = right pairs at that
  tier / every labelled pair. ``strong+weak`` is the two together: what the job links or asks about.
- ``none``, per call: the calls where the engine finds nothing of that kind at strong or weak, against the calls the
  key leaves empty.
- A labelled pair the engine misses is either a candidate it scored ``none`` or never a candidate at all.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, NamedTuple, NotRequired, TypedDict

from a2kay.core.calls.call_evidence import STRONG_MENTIONS, STRONG_TURNS, tier

if TYPE_CHECKING:
    from pathlib import Path

#: A key field and the ref prefix of the targets it labels.
KINDS: Final = {"projects": "project/", "companies": "org/", "people": "person/"}
TIERS: Final = ("strong", "weak", "strong+weak", "none")
SLICES: Final = ("title names it", "transcript only", "no project")

CAVEAT: Final = (
    "Caveat: the key is the project tags the owner approved while re-tagging calls, and those tags mostly follow the "
    "calendar title. Precision and recall for links the title gives are overstated, and the key says little about links "
    "only the transcript supports. Read the 'transcript only' slice for those, and mind how few calls it holds."
)

type Gold = dict[str, dict[str, set[str]]]


class Candidate(TypedDict):
    """One candidate with its raw evidence, as ``capture`` writes it."""

    ref: str
    via: list[str]
    in_title: bool
    mentions: int
    segments: int


class Prediction(TypedDict):
    """One call's prediction: what ``capture`` wrote for it."""

    call: str
    event_title: str | None
    transcript: bool
    candidates: list[Candidate]


type Predictions = dict[str, Prediction]


class Rates(TypedDict):
    predicted: int
    correct: int
    precision: float | None
    recall: float | None


PairCounts = TypedDict("PairCounts", {"strong": Rates, "weak": Rates, "strong+weak": Rates})
Tiers = TypedDict("Tiers", {"strong": Rates, "weak": Rates, "strong+weak": Rates, "none": Rates})
SliceReport = TypedDict("SliceReport", {"calls": int, "strong": Rates, "weak": Rates, "strong+weak": Rates})


class KindReport(TypedDict):
    calls: int
    labelled: int
    captured: int
    without_transcript: int
    tiers: Tiers
    misses: dict[str, int]
    slices: dict[str, SliceReport]


class Bars(TypedDict):
    strong_mentions: int
    strong_turns: int


class Report(TypedDict):
    bar: Bars
    kinds: dict[str, KindReport]
    caveat: str
    key_drift: NotRequired[list[str]]


class Bar(NamedTuple):
    """The strong bar by mentions alone: at least ``mentions`` mentions over at least ``turns`` distinct turns."""

    mentions: int = STRONG_MENTIONS
    turns: int = STRONG_TURNS


def load_gold(path: Path) -> Gold:
    """The key at ``path``: per call, each labelled kind's set of refs; a call's last line wins."""
    gold: Gold = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            gold[str(row["call"])] = {kind: set(row[kind]) for kind in KINDS if kind in row}
    return gold


def load_predictions(path: Path) -> Predictions:
    """Saved predictions at ``path``, by call."""
    rows: list[Prediction] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {row["call"]: row for row in rows}


def _tiers(prediction: Prediction | None, prefix: str, bar: Bar) -> dict[str, str]:
    """Each candidate of one kind and its tier under ``bar``."""
    found: dict[str, str] = {}
    for c in prediction["candidates"] if prediction else []:
        if c["ref"].startswith(prefix):
            found[c["ref"]] = tier(
                in_title=c["in_title"],
                count=c["mentions"],
                turns=c["segments"],
                strong_mentions=bar.mentions,
                strong_turns=bar.turns,
            )
    return found


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _rates(predicted: int, correct: int, labelled: int) -> Rates:
    return {"predicted": predicted, "correct": correct, "precision": _ratio(correct, predicted), "recall": _ratio(correct, labelled)}


def _pair_counts(calls: list[tuple[set[str], dict[str, str]]]) -> PairCounts:
    """Strong, weak and strong+weak over (labelled refs, tiers) per call."""
    labelled = sum(len(truth) for truth, _ in calls)

    def rates(accepted: set[str]) -> Rates:
        picked = [(truth, {ref for ref, t in tiers.items() if t in accepted}) for truth, tiers in calls]
        return _rates(sum(len(p) for _, p in picked), sum(len(p & truth) for truth, p in picked), labelled)

    return {"strong": rates({"strong"}), "weak": rates({"weak"}), "strong+weak": rates({"strong", "weak"})}


def _slice(truth: set[str], prediction: Prediction | None, prefix: str) -> str:
    if not truth:
        return "no project"
    titled = {c["ref"] for c in (prediction["candidates"] if prediction else []) if c["in_title"] and c["ref"].startswith(prefix)}
    return "title names it" if truth & titled else "transcript only"


def _score_kind(kind: str, gold: Gold, predictions: Predictions, bar: Bar) -> KindReport:
    prefix = KINDS[kind]
    calls = [(call, labels[kind]) for call, labels in gold.items() if kind in labels]
    per_call = [(truth, _tiers(predictions.get(call), prefix, bar)) for call, truth in calls]
    pairs = _pair_counts(per_call)
    nothing = [truth for truth, found in per_call if not any(t in {"strong", "weak"} for t in found.values())]
    none = _rates(len(nothing), sum(not truth for truth in nothing), sum(not truth for truth, _ in per_call))
    tiers: Tiers = {"strong": pairs["strong"], "weak": pairs["weak"], "strong+weak": pairs["strong+weak"], "none": none}
    misses = {"candidate, tier none": 0, "not a candidate": 0, "call not captured": 0}
    for (call, truth), (_, found) in zip(calls, per_call, strict=True):
        for ref in truth:
            if call not in predictions:
                misses["call not captured"] += 1
            elif ref not in found:
                misses["not a candidate"] += 1
            elif found[ref] == "none":
                misses["candidate, tier none"] += 1
    slices: dict[str, SliceReport] = {}
    for name in SLICES:
        members = [
            (truth, found)
            for (call, truth), (_, found) in zip(calls, per_call, strict=True)
            if _slice(truth, predictions.get(call), prefix) == name
        ]
        counts = _pair_counts(members)
        slices[name] = {"calls": len(members), "strong": counts["strong"], "weak": counts["weak"], "strong+weak": counts["strong+weak"]}
    captured = [predictions[call] for call, _ in calls if call in predictions]
    return {
        "calls": len(calls),
        "labelled": sum(len(truth) for _, truth in calls),
        "captured": len(captured),
        "without_transcript": sum(not p["transcript"] for p in captured),
        "tiers": tiers,
        "misses": misses,
        "slices": slices,
    }


def score(gold: Gold, predictions: Predictions, bar: Bar | None = None) -> Report:
    """Every labelled kind's numbers, under ``bar`` (the engine's own by default)."""
    bar = bar or Bar()
    kinds = [kind for kind in KINDS if any(kind in labels for labels in gold.values())]
    return {
        "bar": {"strong_mentions": bar.mentions, "strong_turns": bar.turns},
        "kinds": {kind: _score_kind(kind, gold, predictions, bar) for kind in kinds},
        "caveat": CAVEAT,
    }


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.0%}"


def render(report: Report) -> str:
    """The report as Markdown, the caveat beside the numbers."""
    bar = report["bar"]
    lines = [
        "# Call attribution eval",
        "",
        f"Strong bar: the title names it, or >= {bar['strong_mentions']} mentions in >= {bar['strong_turns']} turns.",
        "",
        f"> {report['caveat']}",
    ]
    for kind, numbers in report["kinds"].items():
        lines += [
            "",
            f"## {kind}",
            "",
            (
                f"{numbers['calls']} calls in the key, {numbers['labelled']} labelled pairs; {numbers['captured']} captured, "
                f"{numbers['without_transcript']} of them without a transcript."
            ),
            "",
            "| tier | predicted | correct | precision | recall |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {name} | {t['predicted']} | {t['correct']} | {_pct(t['precision'])} | {_pct(t['recall'])} |"
            for name, t in (
                ("strong", numbers["tiers"]["strong"]),
                ("weak", numbers["tiers"]["weak"]),
                ("strong+weak", numbers["tiers"]["strong+weak"]),
                ("none", numbers["tiers"]["none"]),
            )
        ]
        lines += ["", "Misses: " + ", ".join(f"{why} {count}" for why, count in numbers["misses"].items()) + ".", ""]
        lines += ["| slice | calls | strong P | strong R | strong+weak P | strong+weak R |", "|---|---|---|---|---|---|"]
        for name, s in numbers["slices"].items():
            lines.append(
                f"| {name} | {s['calls']} | {_pct(s['strong']['precision'])} | {_pct(s['strong']['recall'])} | "
                f"{_pct(s['strong+weak']['precision'])} | {_pct(s['strong+weak']['recall'])} |"
            )
    lines += ["", "The none tier is per call: calls with nothing at strong or weak, against calls the key leaves empty."]
    return "\n".join(lines) + "\n"


__all__ = [
    "CAVEAT",
    "KINDS",
    "Bar",
    "Candidate",
    "Gold",
    "Prediction",
    "Predictions",
    "Report",
    "load_gold",
    "load_predictions",
    "render",
    "score",
]
