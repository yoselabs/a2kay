"""`python -m evals.filing` (or `just eval-filing`): vault | prepare | batch | measure. See README.md."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evals.filing.measure import RunReport, group_table, measure_run, unit_table
from evals.filing.runs import COHORTS, INDEXES, REPO, build_template, load_key, prepare_run, run_command


def _vault(args: argparse.Namespace) -> int:
    count = build_template(Path(args.out), seed=args.seed, repo=Path(args.repo))
    print(f"template vault at {args.out}: {count} entities (seed {args.seed})")
    return 0


def _prepare(args: argparse.Namespace) -> int:
    run = Path(args.run_dir)
    prompt = prepare_run(run, task_name=args.task, template=Path(args.template), cohort=args.cohort, index=args.index, repo=Path(args.repo),
                         attach_scratch=args.attach_scratch)  # fmt: skip
    print(f"run folder: {run}\n\nPROMPT (also in {run}/prompt.txt):\n{prompt}\n\nrun it (Claude Code):\n  {run_command(run)}")
    return 0


def _batch(args: argparse.Namespace) -> int:
    key = load_key()
    root = Path(args.root)
    tasks = args.tasks.split(",") if args.tasks else list(key["tasks"])
    lines = ["# Runs", ""]
    for task in tasks:
        n = args.boundary_n if any(u.get("boundary") for u in key["tasks"][task]["units"]) else args.n
        for cohort in args.cohorts.split(","):
            for index in args.indexes.split(","):
                for k in range(1, n + 1):
                    run = root / f"{task}-{cohort}-{index}-{k}"
                    prepare_run(
                        run,
                        task_name=task,
                        template=Path(args.template),
                        cohort=cohort,
                        index=index,
                        repo=Path(args.repo),
                        attach_scratch=args.attach_scratch,
                    )
                    lines += [f"## {run.name}", "", (run / "prompt.txt").read_text().strip(), "", f"    {run_command(run)}", ""]
    (root / "RUNS.md").write_text("\n".join(lines))
    print(f"{len(lines)} lines of prompts and commands in {root}/RUNS.md")
    return 0


def _measure(args: argparse.Namespace) -> int:
    key = load_key(Path(args.key) if args.key else None)
    dirs = [Path(d) for d in args.runs]
    if args.root:
        dirs += sorted(p for p in Path(args.root).iterdir() if (p / "run.json").exists())
    reports: list[RunReport] = [measure_run(d, key) for d in dirs]
    text = "# Filing eval numbers\n\n" + group_table(reports) + "\n" + unit_table(reports, show_pairs=args.show_pairs) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    if args.json:
        Path(args.json).write_text(
            json.dumps([r.__dict__ for r in reports], default=lambda o: o.__dict__, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.filing", description=__doc__)
    parser.add_argument("--out-dir", help="`just eval` passes this; a bare run has nothing to score, so it says SKIPPED")
    sub = parser.add_subparsers(dest="cmd")
    v = sub.add_parser("vault", help="build the template vault (~345 fictional entities)")
    v.add_argument("--out", required=True)
    v.add_argument("--seed", type=int, default=7)
    v.add_argument("--repo", default=str(REPO), help="the a2kay checkout under test")
    v.set_defaults(fn=_vault)
    for name, fn, help_ in (("prepare", _prepare, "make one isolated run folder and print its prompt"), ("batch", _batch, "make many")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--template", required=True, help="the template vault from `vault`")
        p.add_argument("--repo", default=str(REPO))
        p.add_argument("--attach-scratch", action="store_true", help="allow attaching files from the run's scratch (off = eval 2's rule)")
        p.set_defaults(fn=fn)
        if name == "prepare":
            p.add_argument("--run-dir", required=True)
            p.add_argument("--task", required=True, choices=list(load_key()["tasks"]))
            p.add_argument("--cohort", choices=COHORTS, default="cli")
            p.add_argument("--index", choices=INDEXES, default="built")
        else:
            p.add_argument("--root", required=True, help="folder that gets one subfolder per run")
            p.add_argument("--tasks", help="comma list; default all four")
            p.add_argument("--cohorts", default="cli")
            p.add_argument("--indexes", default="built,unbuilt")
            p.add_argument("-n", type=int, default=3, help="runs per cell")
            p.add_argument("--boundary-n", type=int, default=5, help="runs per cell for tasks with boundary units")
    m = sub.add_parser("measure", help="print the numbers table from finished runs")
    m.add_argument("runs", nargs="*", help="run folders")
    m.add_argument("--root", help="measure every run folder under it")
    m.add_argument("--key", help="another answer key")
    m.add_argument("--out", help="also write the report here")
    m.add_argument("--json", help="also write the per-run numbers here")
    m.add_argument("--show-pairs", action="store_true", help="show which entity each key unit was paired with")
    m.set_defaults(fn=_measure)
    args = parser.parse_args(argv)
    if args.cmd is None:
        print("SKIPPED: the filing eval needs a model-driven agent to do the filing; see src/evals/filing/README.md for the subcommands")
        return 0
    code: int = args.fn(args)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
