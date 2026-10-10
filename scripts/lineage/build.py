# ruff: noqa: INP001, T201, PLC0415 — a container-only script; coverage exists only in the test image
"""`make lineage`: which function each unit test aims at, and how many tests aim at each function.

Runs inside the test image (scripts/prune/test.Dockerfile). Method: docs/research/
test-merge-and-complexity.md §2.

1. contexts  the whole suite once with per-test coverage contexts: `scripts/prune/run.py`'s own run,
             in the same `a2kay-prune-ctx` volume, so it is cached while src/ and tests/ are unchanged
             and shared with `make prune`. Marks in `scripts/prune/domains.toml` `exclude_marks` do
             not run, so those tests have no lineage.
2. reach     a test reaches a function when a covered line falls in its body (not its `def` line).
3. baseline  functions more than half the unit tests reach (parsers, store openers) are never a target.
4. act       the act target of a unit test is the last call in its body (Arrange-Act-Assert) whose
             name is a non-baseline function the test reached; on a tie, the higher layer wins.
             Tests that act through a helper resolve to nothing.

Writes `/out/index.json` (every function's shape, its aimed and reaching test counts, every test's
target) and `/out/ranking.md`, mounted at `.lineage/`. Generated, never committed.
"""

from __future__ import annotations

import ast
import collections
import json
import os
import re
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "prune"))
from metrics import functions  # noqa: E402 — the sibling module, after the path insert

APP = Path("/app")
OUT = Path("/out")
BASELINE_SHARE = 0.5
LAYERS = ["entrypoints", "app", "routers", "verb_derivation", "services", "wire", "transport", "core", "bootstrap"]
ENTRYPOINTS = {"serve", "__main__", "cli", "jobsdk", "mcp", "owner", "menubar"}


def layer(path: str) -> str:
    rel = path.removeprefix("src/a2kay/")
    top = rel.split("/")[0].removesuffix(".py")
    if top in ENTRYPOINTS or rel.startswith("bootstrap/jobs"):
        return "entrypoints"
    return top


def rank(path: str) -> int:
    lay = layer(path)
    return LAYERS.index(lay) if lay in LAYERS else len(LAYERS)


def shapes(root: Path) -> dict[str, dict]:
    out = {}
    for p in sorted((root / "src/a2kay").rglob("*.py")):
        rel = str(p.relative_to(root))
        for q, s in functions(p.read_text()).items():
            out[f"{rel}::{q}"] = {"file": rel, **s.asdict()}
    return out


def reach(ctx: dict[str, set[tuple[str, int]]], fns: dict[str, dict]) -> dict[str, set[str]]:
    """Test (parameters folded) -> the functions whose body it ran."""
    spans = collections.defaultdict(list)
    for key, f in fns.items():
        spans[f["file"]].append((f["line"], f["end"], key))
    cache: dict[tuple[str, int], str | None] = {}

    def at(path: str, ln: int) -> str | None:
        best = None
        for s, e, key in spans.get(path, ()):
            if s < ln <= e and (best is None or s > best[0]):
                best = (s, key)
        return best[1] if best else None

    out: dict[str, set[str]] = collections.defaultdict(set)
    for test, lines in ctx.items():
        name = re.sub(r"\[.*\]$", "", test)
        for k in lines:
            if k not in cache:
                cache[k] = at(*k)
            if cache[k] is not None:
                out[name].add(cache[k])
    return out


def call_sequences(root: Path) -> dict[str, list[str]]:
    """Unit test -> the names it calls, in source order."""
    out = {}
    for p in (root / "tests").rglob("test_*.py"):
        if "usecases" in p.parts:
            continue
        rel = str(p.relative_to(root))

        def visit(body: list[ast.stmt], prefix: str, rel: str = rel) -> None:
            for n in body:
                if isinstance(n, ast.ClassDef):
                    visit(n.body, f"{prefix}{n.name}::")
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                    calls = []
                    for c in ast.walk(n):
                        if isinstance(c, ast.Call):
                            f = c.func
                            nm = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
                            if nm:
                                calls.append((c.lineno, c.col_offset, nm))
                    out[f"{rel}::{prefix}{n.name}"] = [nm for _, _, nm in sorted(calls)]

        visit(ast.parse(p.read_text()).body, "")
    return out


def act_targets(unit: dict[str, set[str]], base: set[str], calls: dict[str, list[str]], fns: dict[str, dict]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for test, reached in unit.items():
        byname = collections.defaultdict(list)
        for key in reached - base:
            byname[fns[key]["qual"].rsplit(".", 1)[-1]].append(key)
        target = None
        for nm in reversed(calls.get(test, [])):
            if nm in byname and nm != "__init__":
                target = min(byname[nm], key=lambda k: rank(fns[k]["file"]))
                break
        out[test] = target
    return out


def ranking_md(index: dict) -> str:
    fns = index["functions"]
    aimed = sorted((k for k, f in fns.items() if f["aimed"]), key=lambda k: (-fns[k]["aimed"], -fns[k]["fanout"]))
    n_tests = len(index["tests"])
    n_res = sum(1 for v in index["tests"].values() if v)
    top = aimed[:10]
    lines = [
        "# Test lineage",
        "",
        f"Generated by `make lineage` at `{index['rev'][:10]}` on {index['generated']}"
        f"{' (working tree had uncommitted changes)' if index['dirty'] else ''}. Not committed.",
        "",
        f"- Unit tests with coverage: {n_tests}; with an act target: {n_res} ({100 * n_res // max(n_tests, 1)}%).",
        f"- Scenarios with coverage: {index['n_scenarios']}. Marks not run: {', '.join(index['excluded_marks'])}.",
        f"- Functions aimed at: {len(aimed)}; the top 10 draw {sum(fns[k]['aimed'] for k in top)} tests.",
        f"- Baseline (reached by >{int(BASELINE_SHARE * 100)}% of unit tests, never a target): {len(index['baseline'])} functions.",
        "",
        "`aimed`: unit tests whose act target is the function. `reach`: unit tests that run it. "
        "`scen`: scenarios that run it. `fo`: fan-out (distinct collaborators). `cc`: radon-style complexity.",
        "",
        "| # | function | aimed | fo | cc | st | reach | scen |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, k in enumerate(aimed, 1):
        f = fns[k]
        lines.append(
            f"| {i} | `{f['file'].removeprefix('src/a2kay/')}:{f['line']} {f['qual']}` | {f['aimed']} | {f['fanout']} | "
            f"{f['cc']} | {f['stmts']} | {f['reach_unit']} | {f['reach_scen']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    cfg = tomllib.loads((HERE.parent / "prune" / "domains.toml").read_text())
    import run as prune  # scripts/prune/run.py: its contexts() and their cache

    ctx, _ = prune.contexts(cfg, os.cpu_count() or 4)
    fns = shapes(APP)
    reached = reach(ctx, fns)
    unit = {t: v for t, v in reached.items() if not t.startswith("tests/usecases/")}
    scen = {t: v for t, v in reached.items() if t.startswith("tests/usecases/")}
    n_u, n_s = collections.Counter(), collections.Counter()
    for v in unit.values():
        n_u.update(v)
    for v in scen.values():
        n_s.update(v)
    base = {k for k, c in n_u.items() if c > BASELINE_SHARE * len(unit)}
    act = act_targets(unit, base, call_sequences(APP), fns)
    by_target = collections.defaultdict(list)
    for t, k in act.items():
        if k:
            by_target[k].append(t)
    for k, f in fns.items():
        f.update(aimed=len(by_target[k]), reach_unit=n_u[k], reach_scen=n_s[k], tests=sorted(by_target[k]))
    index = {
        "rev": os.environ.get("LINEAGE_REV", "unknown"),
        "dirty": os.environ.get("LINEAGE_DIRTY", "") not in ("", "0"),
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "excluded_marks": cfg["exclude_marks"],
        "n_scenarios": len(scen),
        "baseline": sorted(base),
        "functions": fns,
        "tests": dict(sorted(act.items())),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "index.json").write_text(json.dumps(index, indent=1))
    (OUT / "ranking.md").write_text(ranking_md(index))
    n_res = sum(1 for v in act.values() if v)
    print(f"lineage: {len(unit)} unit tests, {n_res} with an act target, {len(by_target)} functions aimed at, {time.time() - t0:.0f}s")
    print("\n".join(ranking_md(index).splitlines()[13:23]))


if __name__ == "__main__":
    main()
