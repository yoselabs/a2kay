# ruff: noqa: INP001, T201, PLC0415 — a script: progress on stdout; the prune runner is imported where used
"""`just lineage`: which function each unit test aims at, and how many tests aim at each function.

Runs on the host, from `just lineage`. Method: docs/research/
test-merge-and-complexity.md §2.

1. contexts  the whole suite once with per-test coverage contexts: `scripts/prune/run.py`'s own run,
             in the same cache (~/.cache/a2kay/prune/<checkout>/ctx), so it is cached while src/ and tests/ are unchanged
             and shared with `just prune`. Marks in `scripts/prune/domains.toml` `exclude_marks` do
             not run, so those tests have no lineage.
2. reach     a test reaches a function when a covered line falls in its body (not its `def` line).
3. baseline  functions more than half the unit tests reach (parsers, store openers) are never a target.
4. act       the act target of a unit test is the last src call in its body before its first assert
             (Arrange-Act-Assert), in evaluation order, that the test reached. A call is resolved by
             the test file's imports: a name defined in the test file or imported from tests/, the
             shelf or the stdlib is never the act, and `x.name(...)` matches only src methods. When
             that call is a read-back (`read`, `get`, `outgoing`, a store's `query`, ...) and an
             earlier call changes state, the earlier call is the act. No call before the assert: the
             first assert's own calls, then the whole body. Tests that act only through a helper
             resolve to nothing. Checked against the hand-read top 11 of
             docs/research/test-shape-and-ownership.md §3: 147 of its 176 mis-attributions fixed.

Writes `.lineage/index.json` (every function's shape, its aimed and reaching test counts, every test's
target) and `.lineage/ranking.md`. Generated, never committed.
"""

from __future__ import annotations

import argparse
import ast
import collections
import json
import os
import re
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "prune"))
from metrics import functions  # noqa: E402 — the sibling module, after the path insert

ROOT = HERE.parent.parent
OUT = ROOT / ".lineage"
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


# Names a test calls to look at what an earlier call did. When one of these is the last call before the
# first assert and an earlier method call in the body is not a read, that earlier call is the act.
# A store's `query` is a read-back; a router's `query` is the find verb, the act itself.
READ_NAMES = {"read", "get", "get_node", "outgoing", "incoming", "list", "latest", "load"}
STORE_READ_NAMES = {"query"}


def is_read(name: str, key: str, fns: dict[str, dict]) -> bool:
    return name in READ_NAMES or (name in STORE_READ_NAMES and layer(fns[key]["file"]) != "routers")


def changes_state(name: str, key: str, fns: dict[str, dict]) -> bool:
    """A method, or a function above `core` (whose module functions build values), that is not a read."""
    return ("." in fns[key]["qual"] or layer(fns[key]["file"]) != "core") and not is_read(name, key, fns)


@dataclass(frozen=True)
class Call:
    """One call in a test body, resolved to the src functions it can name."""

    line: int
    col: int
    end: tuple[int, int]  # where the call closes: inner calls close first, so this is evaluation order
    name: str
    keys: frozenset[str]  # exact `file::qual` keys, from the test file's imports
    method: bool  # `x.name(...)` on an object of unknown type: any src method `*.name`


def _module_file(root: Path, dotted: str) -> str | None:
    rel = Path("src", *dotted.split("."))
    for cand in (rel.with_suffix(".py"), rel / "__init__.py"):
        if (root / cand).exists():
            return str(cand)
    return None


def _bindings(root: Path, tree: ast.Module) -> tuple[dict[str, str], dict[str, tuple[str, str]], set[str]]:
    """The test module's names: src modules by alias, src objects by alias, and names that are not src."""
    modules: dict[str, str] = {}
    objects: dict[str, tuple[str, str]] = {}
    local: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                f = _module_file(root, a.name) if a.name.startswith("a2kay") else None
                if f and a.asname:
                    modules[a.asname] = f
        elif isinstance(n, ast.ImportFrom):
            src = n.level == 0 and (n.module or "").startswith("a2kay")
            for a in n.names:
                alias = a.asname or a.name
                if not src:
                    local.add(alias)  # tests' own helpers, the shelf, the stdlib
                    continue
                sub = _module_file(root, f"{n.module}.{a.name}")
                if sub:
                    modules[alias] = sub
                else:
                    objects[alias] = (_module_file(root, n.module or "") or "", a.name)
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            local.add(n.name)
        elif isinstance(n, ast.Assign):
            local.update(t.id for t in n.targets if isinstance(t, ast.Name))
    return modules, objects, local


def _names(f: ast.expr, modules: dict, objects: dict, local: set[str]) -> tuple[str, frozenset[str], bool] | None:  # noqa: PLR0911 — one return per callee form
    """(name, exact src keys, is-a-method-guess) for a callee, or None when it is never src."""
    if isinstance(f, ast.Name):
        if f.id in local or f.id not in objects:
            return None  # a test helper, a builtin or a fixture: never the act
        file, name = objects[f.id]
        return name, frozenset({f"{file}::{name}"}), False
    if not isinstance(f, ast.Attribute):
        return None
    v = f.value
    if isinstance(v, ast.Name) and v.id in modules:
        return f.attr, frozenset({f"{modules[v.id]}::{f.attr}"}), False
    if isinstance(v, ast.Name) and v.id in objects:
        file, cls = objects[v.id]
        return f.attr, frozenset({f"{file}::{cls}.{f.attr}"}), False
    if isinstance(v, ast.Name) and v.id in local:
        return None  # a method of a test-local double
    return f.attr, frozenset(), True


def _resolve(call: ast.Call, modules: dict, objects: dict, local: set[str]) -> Call | None:
    named = _names(call.func, modules, objects, local)
    if named is None:
        return None
    end = (call.end_lineno or call.lineno, call.end_col_offset or 0)
    return Call(call.lineno, call.col_offset, end, *named)


@dataclass
class Body:
    calls: list[Call]
    first_assert: tuple[int, int] | None  # (start, end) lines of the first assert, if any


def test_bodies(root: Path) -> dict[str, Body]:
    """Unit test -> its resolvable calls in source order, and where its first assert is."""
    out = {}
    for p in (root / "tests").rglob("test_*.py"):
        if "usecases" in p.parts:
            continue
        rel = str(p.relative_to(root))
        tree = ast.parse(p.read_text())
        modules, objects, local = _bindings(root, tree)

        def visit(body: list[ast.stmt], prefix: str, rel: str = rel, b: tuple = (modules, objects, local)) -> None:
            for n in body:
                if isinstance(n, ast.ClassDef):
                    visit(n.body, f"{prefix}{n.name}::")
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"):
                    calls = [c for c in (_resolve(x, *b) for x in ast.walk(n) if isinstance(x, ast.Call)) if c]
                    asserts = sorted((a.lineno, a.end_lineno or a.lineno) for a in ast.walk(n) if isinstance(a, ast.Assert))
                    calls.sort(key=lambda c: (c.end, c.line, c.col))
                    out[f"{rel}::{prefix}{n.name}"] = Body(calls, asserts[0] if asserts else None)

        visit(tree.body, "")
    return out


def act_target(body: Body, reached: set[str], base: set[str], methods: dict[str, list[str]], fns: dict[str, dict]) -> str | None:
    """The function the test acts on: see the module docstring, step 4."""

    def hit(c: Call) -> str | None:
        # A call the imports name exactly may be a baseline function (a test of the parser calls the
        # parser); a method on an object of unknown type may not (every test opens a store).
        keys = [k for k in c.keys if k in reached]
        if not keys and c.method:
            keys = [k for k in methods.get(c.name, ()) if k in reached and k not in base]
        return min(keys, key=lambda k: rank(fns[k]["file"])) if keys else None

    fa = body.first_assert
    phases = [body.calls]
    if fa:
        phases = [[c for c in body.calls if c.line < fa[0]], [c for c in body.calls if c.line <= fa[1]], body.calls]
    for calls in phases:
        resolved = [(c, k) for c in calls for k in [hit(c)] if k]
        if not resolved:
            continue
        last, key = resolved[-1]
        if is_read(last.name, key, fns):
            writes = [k for c, k in resolved[:-1] if changes_state(c.name, k, fns)]
            if writes:
                return writes[-1]
        return key
    return None


def act_targets(unit: dict[str, set[str]], base: set[str], bodies: dict[str, Body], fns: dict[str, dict]) -> dict[str, str | None]:
    methods: dict[str, list[str]] = collections.defaultdict(list)
    for key, f in fns.items():
        if "." in f["qual"] and key not in base:
            methods[f["qual"].rsplit(".", 1)[-1]].append(key)
    empty = Body([], None)
    return {t: act_target(bodies.get(t, empty), reached, base, methods, fns) for t, reached in unit.items()}


def ranking_md(index: dict) -> str:
    fns = index["functions"]
    aimed = sorted((k for k, f in fns.items() if f["aimed"]), key=lambda k: (-fns[k]["aimed"], -fns[k]["fanout"]))
    n_tests = len(index["tests"])
    n_res = sum(1 for v in index["tests"].values() if v)
    top = aimed[:10]
    lines = [
        "# Test lineage",
        "",
        (
            f"Generated by `just lineage` at `{index['rev'][:10]}` on {index['generated']}"
            f"{' (working tree had uncommitted changes)' if index['dirty'] else ''}. Not committed."
        ),
        "",
        f"- Unit tests with coverage: {n_tests}; with an act target: {n_res} ({100 * n_res // max(n_tests, 1)}%).",
        f"- Scenarios with coverage: {index['n_scenarios']}. Marks not run: {', '.join(index['excluded_marks'])}.",
        f"- Functions aimed at: {len(aimed)}; the top 10 draw {sum(fns[k]['aimed'] for k in top)} tests.",
        f"- Baseline (reached by >{int(BASELINE_SHARE * 100)}% of unit tests, never a target): {len(index['baseline'])} functions.",
        "",
        (
            "`aimed`: unit tests whose act target is the function. `reach`: unit tests that run it. "
            "`scen`: scenarios that run it. `fo`: fan-out (distinct collaborators). `cc`: radon-style complexity."
        ),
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
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", type=Path, default=ROOT, help="the repo tree (default: this checkout)")
    ap.add_argument("--out", type=Path, default=OUT, help="where index.json and ranking.md go")
    ap.add_argument("--ctx-json", type=Path, help="reuse a contexts file (the cache's ctx.json) instead of running the suite")
    a = ap.parse_args()
    t0 = time.time()
    cfg = tomllib.loads((HERE.parent / "prune" / "domains.toml").read_text())
    if a.ctx_json:
        ctx = {k: {(f, ln) for f, ln in v} for k, v in json.loads(a.ctx_json.read_text()).items()}
    else:
        import run as prune  # scripts/prune/run.py: its contexts() and their cache

        ctx, _ = prune.contexts(cfg, os.cpu_count() or 4)
    fns = shapes(a.root)
    reached = reach(ctx, fns)
    unit = {t: v for t, v in reached.items() if not t.startswith("tests/usecases/")}
    scen = {t: v for t, v in reached.items() if t.startswith("tests/usecases/")}
    n_u, n_s = collections.Counter(), collections.Counter()
    for v in unit.values():
        n_u.update(v)
    for v in scen.values():
        n_s.update(v)
    base = {k for k, c in n_u.items() if c > BASELINE_SHARE * len(unit)}
    act = act_targets(unit, base, test_bodies(a.root), fns)
    by_target: dict[str, list[str]] = collections.defaultdict(list)
    for t, k in act.items():
        if k:
            by_target[k].append(t)
    n_aimed = len(by_target)
    for k, f in fns.items():
        f.update(aimed=len(by_target.get(k, ())), reach_unit=n_u[k], reach_scen=n_s[k], tests=sorted(by_target.get(k, ())))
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
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "index.json").write_text(json.dumps(index, indent=1))
    md = ranking_md(index)
    (a.out / "ranking.md").write_text(md)
    n_res = sum(1 for v in act.values() if v)
    print(f"lineage: {len(unit)} unit tests, {n_res} with an act target, {n_aimed} functions aimed at, {time.time() - t0:.0f}s")
    print("\n".join(line for line in md.splitlines() if line.startswith("| ") and line[2].isdigit() and int(line[2:].split(" ")[0]) <= 10))


if __name__ == "__main__":
    main()
