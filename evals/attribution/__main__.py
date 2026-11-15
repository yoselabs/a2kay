"""`python -m evals.attribution --out-dir DIR` (or `just eval attribution`): score call attribution against the key.

The key is the owner's, outside the repo: `--gold PATH`, else `$A2KAY_ATTRIBUTION_GOLD`, else
`~/.local/share/a2kay-evals/attribution/gold.jsonl`. With no key the eval says SKIPPED and exits 0.

By default it captures predictions from the running server (read verbs only, no model) into `DIR/predictions.jsonl`,
with the vault's current project tags beside them in `DIR/live-tags.jsonl`. `--predictions FILE` scores saved
predictions instead, so a different strong bar (`--strong-mentions`, `--strong-turns`) needs no vault.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from evals.attribution.capture import capture, endpoint_url
from evals.attribution.score import Bar, load_gold, load_predictions, render, score

_DEFAULT_GOLD = Path.home() / ".local/share/a2kay-evals/attribution/gold.jsonl"


def _key_drift(gold_path: Path, live_tags: Path) -> list[str]:
    """Calls whose projects in the vault now differ from the key's."""
    gold = load_gold(gold_path)
    live = load_gold(live_tags)
    return [call for call, labels in gold.items() if "projects" in labels and live.get(call, {}).get("projects") != labels["projects"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.attribution", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--gold", type=Path, default=Path(os.environ.get("A2KAY_ATTRIBUTION_GOLD") or _DEFAULT_GOLD))
    parser.add_argument("--predictions", type=Path, help="score these saved predictions; capture nothing")
    parser.add_argument("--strong-mentions", type=int, default=Bar().mentions)
    parser.add_argument("--strong-turns", type=int, default=Bar().turns)
    parser.add_argument("--instance", default="default", help="the a2kay instance whose running server to ask")
    args = parser.parse_args(argv)
    if not args.gold.is_file():
        print(f"SKIPPED: no answer key at {args.gold} (--gold or $A2KAY_ATTRIBUTION_GOLD)")
        return 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    gold = load_gold(args.gold)
    drift: list[str] = []
    if args.predictions is None:
        predictions_path = args.out_dir / "predictions.jsonl"
        live_tags = args.out_dir / "live-tags.jsonl"
        count = capture(gold, url=endpoint_url(args.instance), out=predictions_path, live_tags=live_tags)
        print(f"captured {count} calls into {predictions_path}", file=sys.stderr)
        drift = _key_drift(args.gold, live_tags)
    else:
        predictions_path = args.predictions
    report = score(gold, load_predictions(predictions_path), Bar(args.strong_mentions, args.strong_turns))
    report["key_drift"] = drift
    text = render(report)
    if drift:
        text += f"\n{len(drift)} calls in the key carry other projects in the vault now: {', '.join(drift)}\n"
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.out_dir / "report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
