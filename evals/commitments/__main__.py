"""`python -m evals.commitments` (or `just eval commitments`): score a filer on the gold calls. See README.md.

Offline: no model is called; the default filer is the real job with a faked model.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evals.commitments.gold import load_gold
from evals.commitments.score import Row, score
from evals.commitments.stubs import STUBS

GOLD = Path(__file__).parent / "gold"


def table(rows: list[Row]) -> str:
    def pct(v: float | None) -> str:
        return "-" if v is None else f"{v:.2f}"

    lines = ["| field | recall | precision | found/gold | right/predicted |", "|---|---|---|---|---|"]
    lines += [f"| {r.field} | {pct(r.recall)} | {pct(r.precision)} | {r.found}/{r.gold} | {r.right}/{r.predicted} |" for r in rows]
    return "\n".join(lines)


def below(rows: list[Row], minimum: float) -> list[str]:
    """The `field recall|precision` entries under the bar (a field with nothing to judge is not under it)."""
    bad = [f"{r.field} recall" for r in rows if r.recall is not None and r.recall < minimum]
    return bad + [f"{r.field} precision" for r in rows if r.precision is not None and r.precision < minimum]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evals.commitments")
    parser.add_argument("--stub", choices=sorted(STUBS), default="job", help="the filer to score (default: the real job, model faked)")
    parser.add_argument("--gold", default=str(GOLD))
    parser.add_argument("--min", type=float, default=0.0, help="exit 1 when any recall or precision is under this")
    parser.add_argument("--out-dir", default=None, help="write report.md and report.json here")
    args = parser.parse_args(argv)
    gold = load_gold(Path(args.gold))
    rows = score(gold, STUBS[args.stub](gold))
    report = f"# commitments eval: stub {args.stub}, {len(gold.calls)} calls, {len(gold.tasks)} gold tasks\n\n{table(rows)}\n"
    print(report)
    if args.out_dir:
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(report)
        (out / "report.json").write_text(json.dumps([r.__dict__ for r in rows], indent=2))
    bad = below(rows, args.min)
    if bad:
        print(f"under {args.min}: {', '.join(bad)}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
