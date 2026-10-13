# ruff: noqa: INP001, T201, PLC0415 — a script: progress on stdout; mutmut and libcst are not project
# dependencies (`just prune` adds them for its run), so they are imported where used.
"""Prove which unit tests of one domain can be deleted: `just prune <domain>`.

Runs on the host, from `just prune`, which adds mutmut to the project's environment. The contexts run
reads the checkout; everything after it works on a copy (the checkout's tracked and unignored files)
under the cache folder, so nothing here writes into the checkout but the report. The pipeline is
docs/research/test-pruning-method.md §3.3, with one change learned on the index domain: mutmut
only generates the mutants, and this script runs them, so each mutant runs against only the tests
whose coverage context reaches *its lines* (not every test that reaches its function).

1. contexts  the whole suite once with per-test coverage contexts (cached while tests/ and src/
             are unchanged).
2. filter    candidates: unit tests owned by the domain whose covered lines are all covered by
             the scenarios or by other unit tests. Kept set: every other test reaching the
             domain's modules, scenarios included.
3. generate  mutmut mutants on the domain's modules, only on lines the candidates cover.
4. clean     the selected tests run twice on the mutants tree with no mutant live; any that fail
             (flaky, or reading the source and seeing mutmut's trampolines) are left out.
5. stage A   each mutant against the candidates covering its lines, with -x: K = mutants they kill.
6. stage B   each mutant in K against the kept tests covering its lines, with -x. L = what survives;
             L alone re-runs its candidates without -x, to name every candidate that kills it.
7. decide    a greedy set of candidates that kills every mutant in L is kept; the rest can go.
8. verify    each mutant in L against the kept tests plus the keepers: it must be killed.

Stage A ran without -x over every mutant until the `entities` pass: hours in a domain whose modules
most tests reach. With -x a killed mutant stops at its first failing candidate; L is the same.

Every report also lists the candidates that catch nothing (stage A ran them against a mutant and
none failed). `--full` (`just prune <d> full`) mutates every line any test covers in the
domain, runs stage A without -x as a census over every owned unit test, and stage B over every mutant the
census left to the kept set: the report (to .prune/<domain>-full) then lists every owned test that
catches nothing and the surviving mutants by function, the behaviour nothing checks.

The contexts run follows child processes (`a2kay serve`, the daemon, the bridge, jobsdk): see
coverage.toml. A mutant follows them too: the child inherits MUTANT_UNDER_TEST and PYTHONPATH.

Only pytest's exit code 1 is a kill in stage B; a hang (timeout) also counts as detected there. In
stage A a hang or a run pytest cannot complete (exit 2-4: a mutant that renames a parametrized
test or breaks collection) counts as a kill credited to every candidate that ran: the safe
direction both times.

Results are cached per mutant (keyed by its diff, its tests and their files) under
~/.cache/a2kay/prune/<checkout>/<domain>/{a,b}, so a repeat re-runs only what changed; the contexts
are cached beside them in ctx/, shared by every domain and by `just lineage`. The report goes to
.prune/<domain>. Nothing here edits tests/: deleting is a separate, reviewed step.
"""

from __future__ import annotations

import argparse
import collections
import difflib
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# One cache per checkout: two worktrees never share a mutants tree or each other's results.
STATE = (
    Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    / "a2kay"
    / "prune"
    / f"{ROOT.name}-{hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]}"
)
OUT = ROOT / ".prune"
# The domain's own folders, set by `use_domain`: stage A's tree and results in a/, stage B's in b/.
DOM = STATE / "_"
TREE = DOM / "a" / "tree"
MUTANTS = TREE / "mutants"


def use_domain(domain: str) -> None:
    global DOM, TREE, MUTANTS  # noqa: PLW0603 — one run, one domain: set once, before any stage
    DOM = STATE / domain
    TREE = DOM / "a" / "tree"
    MUTANTS = TREE / "mutants"


# pytest's own exit codes: 0 passed, 1 tests failed, 2 interrupted, 3 internal error, 4 usage, 5 none.
KILL = 1


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, out: Path | None = None) -> int:
    log(f"$ {' '.join(cmd[:8])}{' ...' if len(cmd) > 8 else ''}  (cwd {cwd})")
    full_env = {**os.environ, **(env or {})}
    if out is None:
        return subprocess.run(cmd, cwd=cwd, env=full_env, check=False).returncode
    with out.open("w") as fh:
        return subprocess.run(cmd, cwd=cwd, env=full_env, stdout=fh, stderr=subprocess.STDOUT, check=False).returncode


# ---------------------------------------------------------------------------------------- config


def load_config(domain: str) -> dict:
    cfg = tomllib.loads((HERE / "domains.toml").read_text())
    if domain not in cfg["domains"]:
        sys.exit(f"unknown domain {domain!r}; known: {', '.join(cfg['domains'])}")
    return cfg


def module_globs(cfg: dict, domain: str) -> list[str]:
    return [f"src/a2kay/{m}" for m in cfg["domains"][domain]["modules"]]


def domain_of_file(cfg: dict, path: str) -> str | None:
    for name, d in cfg["domains"].items():
        if any(fnmatch.fnmatch(path, f"src/a2kay/{m}") for m in d["modules"]):
            return name
    return None


def marks_expr(cfg: dict) -> str:
    return " and ".join(f"not {m}" for m in cfg["exclude_marks"])


def skipped(cfg: dict, test_id: str) -> bool:
    path = test_id.split("::", 1)[0]
    return any(fnmatch.fnmatch(path, g) for g in cfg["skip"])


def norm(item: str) -> str:
    """The node id pytest takes on its command line: xdist's `--dist loadgroup` appends `@<group>`."""
    return re.sub(r"@[\w.-]+$", "", item)


def func_of(item: str) -> str:
    return re.sub(r"\[.*\]$", "", item)


def file_of(item: str) -> str:
    return item.split("::", 1)[0]


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for sub in ("src", "tests"):
        for p in sorted((root / sub).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                h.update(str(p.relative_to(root)).encode())
                h.update(p.read_bytes())
    return h.hexdigest()[:16]


# -------------------------------------------------------------------------------------- contexts


def contexts(cfg: dict, workers: int) -> tuple[dict[str, set[tuple[str, int]]], dict[str, float]]:
    """Per-test covered lines over the whole suite, and the duration of every test that passed."""
    d = STATE / "ctx"
    d.mkdir(parents=True, exist_ok=True)
    cov_cfg = HERE / "coverage.toml"
    key = "|".join([tree_hash(ROOT), marks_expr(cfg), hashlib.sha256(cov_cfg.read_bytes()).hexdigest()[:8]])
    if (d / "key").exists() and (d / "key").read_text() == key and (d / "ctx.json").exists():
        log(f"contexts: cached ({key})")
    else:
        for p in d.glob(".coverage*"):
            p.unlink()
        rc = run(
            [
                "python",
                "-m",
                "pytest",
                "-q",
                "-n",
                str(workers),
                "--dist",
                "loadgroup",
                "-p",
                "no:cacheprovider",
                "-p",
                "no:randomly",
                "-m",
                marks_expr(cfg),
                "--cov=a2kay",
                f"--cov-config={cov_cfg}",
                "--cov-context=test",
                "--cov-report=",
                f"--junitxml={d / 'junit.xml'}",
            ],
            cwd=ROOT,
            env={"COVERAGE_FILE": str(d / ".coverage")},
            out=d / "pytest.log",
        )
        log(f"contexts: pytest exit {rc}")
        from coverage import CoverageData
        from coverage.data import combine_parallel_data

        data = CoverageData(str(d / ".coverage"))
        data.read()
        # A child that outlived pytest-cov's own combine (a grandchild the daemon spawned) saved a
        # file of its own; its lines carry its test's context all the same.
        stragglers = sorted(d.glob(".coverage.*"))
        if stragglers:
            log(f"contexts: combining {len(stragglers)} late child data files")
            combine_parallel_data(data, data_paths=[str(p) for p in stragglers], keep=False)
            data.write()
        by: dict[str, set[tuple[str, int]]] = collections.defaultdict(set)
        for f in data.measured_files():
            short = "src/a2kay/" + f.split("src/a2kay/")[-1]
            for ln, ctxs in (data.contexts_by_lineno(f) or {}).items():
                for c in ctxs:
                    if c:
                        by[norm(c.rsplit("|", 1)[0])].add((short, ln))
        (d / "ctx.json").write_text(json.dumps({k: sorted(v) for k, v in by.items()}))
        (d / "passed.json").write_text(json.dumps(junit_passed(d / "junit.xml")))
        (d / "key").write_text(key)
    raw = json.loads((d / "ctx.json").read_text())
    by = {k: {(f, ln) for f, ln in v} for k, v in raw.items()}
    return by, json.loads((d / "passed.json").read_text())


def junit_ids(path: Path, root: Path) -> list[tuple[str, ET.Element]]:
    out = []
    for tc in ET.parse(path).getroot().iter("testcase"):  # noqa: S314 — pytest's own junit file
        cls, name = tc.get("classname", ""), tc.get("name", "")
        # classname is dotted: tests.routers.test_x[.Class]; rebuild the node id.
        parts = cls.split(".")
        for i in range(len(parts), 0, -1):
            p = "/".join(parts[:i]) + ".py"
            if (root / p).exists():
                out.append((norm("::".join([p, *parts[i:], name])), tc))
                break
    return out


def junit_passed(path: Path) -> dict[str, float]:
    return {
        t: float(tc.get("time", "0")) for t, tc in junit_ids(path, ROOT) if not any(ch.tag in ("failure", "error", "skipped") for ch in tc)
    }


# ---------------------------------------------------------------------------------------- filter


def select(cfg: dict, domain: str, by: dict, passed: dict) -> tuple[list[str], list[str], list[str], dict]:
    """Candidates, the kept selection, and the owned unit tests that ran green (item ids) for the domain."""
    scen_lines: set[tuple[str, int]] = set()
    for t, lines in by.items():
        if t.startswith("tests/usecases/"):
            scen_lines |= lines
    count: collections.Counter[tuple[str, int]] = collections.Counter()
    unit = {t: v for t, v in by.items() if not t.startswith("tests/usecases/")}
    for v in unit.values():
        count.update(v)
    owner: dict[str, str | None] = {}
    candidates, unique_kept = [], []
    file_domain: dict[str, str | None] = {}
    for t, lines in unit.items():
        per: collections.Counter[str] = collections.Counter()
        for f, _ in lines:
            if f not in file_domain:
                file_domain[f] = domain_of_file(cfg, f)
            if file_domain[f]:
                per[file_domain[f]] += 1
        owner[t] = per.most_common(1)[0][0] if per else None
        if owner[t] != domain or t not in passed or skipped(cfg, t):
            continue
        unique = [x for x in lines if x not in scen_lines and count[x] == 1]
        (unique_kept if unique else candidates).append(t)
    globs = module_globs(cfg, domain)
    reach = {t for t, lines in by.items() if t in passed and any(any(fnmatch.fnmatch(f, g) for g in globs) for f, _ in lines)}
    cand_set = set(candidates)
    kept = sorted(t for t in reach if t not in cand_set)
    owned = sorted(t for t in unit if owner[t] == domain and t in passed and not skipped(cfg, t))
    stats = {
        "owned": sum(1 for t in unit if owner[t] == domain),
        "owned_skipped_or_failed": sum(1 for t in unit if owner[t] == domain and (t not in passed or skipped(cfg, t))),
        "owned_with_unique_lines": len(unique_kept),
        "candidates": len(candidates),
        "kept_selection": len(kept),
        "kept_scenarios": sum(1 for t in kept if t.startswith("tests/usecases/")),
    }
    return sorted(candidates), kept, owned, stats


# -------------------------------------------------------------------------------------- generate


def sync_tree(dst: Path) -> None:
    """dst becomes a copy of the checkout (its tracked and unignored files), keeping dst/mutants."""
    dst.mkdir(parents=True, exist_ok=True)
    for p in dst.iterdir():
        if p.name == "mutants":
            continue
        shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    for rel in sorted({f for f in listed.decode().split("\0") if f}):
        src = ROOT / rel
        if rel.split("/", 1)[0] == "mutants" or not (src.exists() or src.is_symlink()):
            continue
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst / rel, follow_symlinks=False)


def toml_list(xs: list[str]) -> str:
    return "[" + ", ".join(json.dumps(x) for x in xs) + "]"


GEN = r"""
import json, os, sys
from pathlib import Path
from mutmut.state import state
from mutmut.utils.file_utils import copy_also_copy_files, copy_src_dir
from mutmut.__main__ import create_mutants
lines = json.load(open(sys.argv[1]))
state()._covered_lines = {str((Path("mutants") / f).absolute()): set(v) for f, v in lines.items()}
state()._excluded_lines = {}
copy_src_dir()
copy_also_copy_files()
s = create_mutants(int(sys.argv[2]))
print("generated", s.mutated, "files mutated", s.ignored, "ignored")
"""


def generate(cfg: dict, domain: str, covered: dict[str, list[int]], workers: int, logdir: Path) -> None:
    """Mutants on the domain's modules, on the lines the candidates cover."""
    sync_tree(TREE)
    shutil.rmtree(MUTANTS, ignore_errors=True)
    base = (ROOT / "pyproject.toml").read_text()
    # The suite's coverage settings would measure the original tree, not mutants/src.
    base = re.sub(r"(?ms)^\[tool\.coverage\.run\]\n.*?(?=^\[)", "", base)
    base += f"""
[tool.mutmut]
source_paths = ["src"]
only_mutate = {toml_list(module_globs(cfg, domain))}
mutate_only_covered_lines = true
also_copy = ["README.md", "docs/", "AGENTS.md", "CLAUDE.md", "openspec/", "policies/"]
"""
    (TREE / "pyproject.toml").write_text(base)
    (DOM / "a" / "covered.json").write_text(json.dumps(covered))
    rc = run(["python", "-c", GEN, str(DOM / "a" / "covered.json"), str(workers)], cwd=TREE, out=logdir / "generate.log")
    if rc != 0:
        sys.exit(f"generate failed (exit {rc}); see {logdir / 'generate.log'}")


def mutants_and_lines() -> dict[str, dict]:
    """Every mutant: its source file, the original lines it changes, and its diff."""
    import libcst as cst

    os.chdir(TREE)
    from mutmut.mutation.diff_apply import get_diff_for_mutant, read_functions_from_index
    from mutmut.utils.format_utils import orig_function_and_class_names_from_key

    out: dict[str, dict] = {}
    for meta in sorted(MUTANTS.rglob("*.py.meta")):
        names = list(json.loads(meta.read_text()).get("exit_code_by_key", {}))
        if not names:
            continue
        path = str(meta.relative_to(MUTANTS))[: -len(".meta")]
        orig_src = (TREE / path).read_text()
        orig_lines = orig_src.split("\n")
        module = cst.parse_module(orig_src)
        stmt_spans = statement_spans(orig_src)
        for name in names:
            fname, cname = orig_function_and_class_names_from_key(name)
            target = find_def(module, fname.rpartition(".")[-1], cname)
            fns = read_functions_from_index(name, path)
            if target is None or fns is None:
                out[name] = {"file": path, "lines": [], "diff": name}
                continue
            mutated = module.deep_replace(target, fns[1].with_changes(name=cst.Name(target.name.value))).code.split("\n")
            changed: set[int] = set()
            for op, i1, i2, _, _ in difflib.SequenceMatcher(a=orig_lines, b=mutated, autojunk=False).get_opcodes():
                if op in ("replace", "delete"):
                    changed |= set(range(i1 + 1, i2 + 1))
                elif op == "insert":
                    changed.add(max(i1, 1))
            lines: set[int] = set()
            for ln in changed:
                lines |= stmt_spans.get(ln, {ln})
            out[name] = {"file": path, "lines": sorted(lines), "diff": get_diff_for_mutant(name, path=path)}
    os.chdir("/")
    return out


def find_def(module: Any, fname: str, cname: str | None) -> Any:
    import libcst as cst

    for child in module.body:
        if cname is None and isinstance(child, cst.FunctionDef) and child.name.value == fname:
            return child
        is_class = isinstance(child, cst.ClassDef) and child.name.value == cname
        if cname is not None and is_class and isinstance(child.body, cst.IndentedBlock):
            for m in child.body.body:
                if isinstance(m, cst.FunctionDef) and m.name.value == fname:
                    return m
    return None


def statement_spans(src: str) -> dict[int, set[int]]:
    """For each line, the lines of the innermost statement holding it (a compound statement's
    header only). Coverage records some lines of a multi-line statement, not all of them."""
    import ast

    spans: dict[int, set[int]] = {}

    def visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                end = child.end_lineno or child.lineno
                body = getattr(child, "body", None)
                if isinstance(body, list) and body and isinstance(body[0], ast.stmt):
                    end = max(child.lineno, body[0].lineno - 1)
                span = set(range(child.lineno, end + 1))
                for ln in span:
                    spans[ln] = span
            visit(child)

    visit(ast.parse(src))
    return spans


# ------------------------------------------------------------------------------------------ runs


def pytest_cmd(tests: list[str], marks: str, basetemp: str, *, stop_first: bool) -> list[str]:
    cmd = [
        "python",
        "-m",
        "pytest",
        "-q",
        "-rfE",
        "-p",
        "no:cov",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:randomly",
        "-o",
        "addopts=--strict-markers",
        "--basetemp",
        basetemp,
        "-m",
        marks,
    ]
    return [*cmd, *(["-x"] if stop_first else []), *tests]


def run_mutant(mutant: str, tests: list[str], marks: str, timeout: float, *, stop_first: bool) -> tuple[str, list[str]]:
    """Status (killed, survived, timeout, error) and the tests that failed, with `mutant` live."""
    tmp = tempfile.mkdtemp(prefix="m-", dir="/tmp")
    env = {
        **os.environ,
        "MUTANT_UNDER_TEST": mutant,
        "PYTHONPATH": str(MUTANTS / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": tmp,
    }
    try:
        p = subprocess.run(
            pytest_cmd(tests, marks, f"{tmp}/pt", stop_first=stop_first),
            cwd=MUTANTS,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return "timeout", []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = re.findall(r"^(?:FAILED|ERROR) (\S+?)(?: - .*)?$", p.stdout, re.MULTILINE)
    if p.returncode == KILL:
        return "killed", failed
    if p.returncode == 0:
        return "survived", []
    return "error", [f"exit {p.returncode}: {p.stdout[-300:]}"]


def clean_failures(tests: list[str], marks: str, workers: int, logdir: Path) -> set[str]:
    """Tests that fail on the mutants tree with no mutant live (twice, to catch flaky ones)."""
    bad: set[str] = set()
    env = {"PYTHONPATH": str(MUTANTS / "src"), "MUTANT_UNDER_TEST": "", "PYTHONDONTWRITEBYTECODE": "1"}
    for i in (1, 2):
        junit = DOM / "a" / f"clean{i}.xml"
        cmd = [
            "python",
            "-m",
            "pytest",
            "-q",
            "-n",
            str(workers),
            "--dist",
            "loadgroup",
            "-p",
            "no:cov",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-m",
            marks,
            f"--junitxml={junit}",
            *tests,
        ]
        rc = run(cmd, cwd=MUTANTS, env=env, out=logdir / f"clean{i}.log")
        if rc not in (0, 1):
            sys.exit(f"clean run {i} failed to run (exit {rc}); see {logdir / f'clean{i}.log'}")
        for t, tc in junit_ids(junit, MUTANTS):
            if any(ch.tag in ("failure", "error") for ch in tc):
                bad.add(t)
        for d in Path(tempfile.gettempdir()).glob("pytest-of-*"):
            shutil.rmtree(d, ignore_errors=True)
    return bad


def cache_key(info: dict, tests: list[str], file_hash: dict[str, str], *, stop_first: bool) -> str:
    h = hashlib.sha256(info["diff"].encode())
    h.update(json.dumps([tests, sorted({file_hash.get(file_of(t), "") for t in tests}), stop_first]).encode())
    return h.hexdigest()[:24]


def run_stage(
    tag: str,
    jobs: dict[str, list[str]],
    *,
    infos: dict[str, dict],
    durations: dict[str, float],
    marks: str,
    workers: int,
    file_hash: dict[str, str],
    stop_first: bool,
) -> dict[str, dict]:
    """Run every mutant in `jobs` against its tests, in parallel, with a per-mutant result cache."""
    cache_dir = DOM / ("a" if tag.startswith("a") else "b")
    cache_f = cache_dir / f"cache_{tag}.json"
    cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    results: dict[str, dict] = {}
    todo = []
    for m, tests in jobs.items():
        if not tests:
            results[m] = {"status": "no tests", "failed": [], "ran": 0}
            continue
        k = cache_key(infos[m], tests, file_hash, stop_first=stop_first)
        if k in cache:
            results[m] = cache[k]
        else:
            todo.append((m, tests, k))
    log(f"stage {tag}: {len(jobs)} mutants, {len(todo)} to run, {len(jobs) - len(todo)} cached")
    t0, done = time.time(), 0

    def one(job: tuple[str, list[str], str]) -> tuple[str, str, dict]:
        m, tests, k = job
        timeout = 60 + 10 * sum(durations.get(t, 1.0) for t in tests)
        status, failed = run_mutant(m, tests, marks, timeout, stop_first=stop_first)
        return m, k, {"status": status, "failed": failed, "ran": len(tests)}

    with ThreadPoolExecutor(workers) as ex:
        for fut in as_completed([ex.submit(one, j) for j in todo]):
            m, k, r = fut.result()
            results[m] = cache[k] = r
            done += 1
            if done % 200 == 0:
                cache_f.write_text(json.dumps(cache))
                log(f"stage {tag}: {done}/{len(todo)} in {time.time() - t0:.0f}s")
    cache_f.write_text(json.dumps(cache))
    return results


def covering(tests: list[str], by: dict, info: dict) -> list[str]:
    want = {(info["file"], ln) for ln in info["lines"]}
    return sorted(t for t in tests if by.get(t, set()) & want)


def greedy_cover(killers: dict[str, set[str]]) -> dict[str, list[str]]:
    todo = {m for m, ks in killers.items() if ks}
    keep: dict[str, list[str]] = {}
    while todo:
        score: collections.Counter[str] = collections.Counter()
        for m in todo:
            score.update(killers[m])
        best, _ = min(score.items(), key=lambda kv: (-kv[1], kv[0]))
        covered = sorted(m for m in todo if best in killers[m])
        keep[best] = covered
        todo -= set(covered)
    return keep


# ---------------------------------------------------------------------------------------- main


def credited(r: dict, ran: list[str]) -> set[str]:
    """The tests a mutant run credits with the kill: the failing ones, or every test that ran on a
    hang or a run pytest could not finish (the safe direction for deleting)."""
    if r["status"] == "killed":
        return {f for f in r["failed"] if f in set(ran)} or set(ran)
    if r["status"] in ("timeout", "error"):
        return set(ran)
    return set()


def by_function(mutants: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = collections.defaultdict(list)
    for m in mutants:
        fn, _, num = m.rpartition("__mutmut_")
        out[fn].append(num)
    return {fn: sorted(nums, key=int) for fn, nums in sorted(out.items())}


def main() -> None:  # noqa: PLR0915 — the pipeline's stages, read top to bottom
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--domain", required=True)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument(
        "--full",
        action="store_true",
        help="mutate every line any test covers in the domain, not only the candidates' lines, and run "
        "each mutant against every owned unit test without -x: lists surviving mutants and the owned "
        "tests that catch nothing; the report goes to <domain>-full",
    )
    a = ap.parse_args()
    cfg = load_config(a.domain)
    marks = marks_expr(cfg)
    out = OUT / (a.domain + ("-full" if a.full else ""))
    out.mkdir(parents=True, exist_ok=True)
    use_domain(a.domain)
    (DOM / "a").mkdir(parents=True, exist_ok=True)
    (DOM / "b").mkdir(parents=True, exist_ok=True)
    timings: dict[str, float] = {}
    t = time.time()

    by, passed = contexts(cfg, a.workers)
    timings["contexts"] = time.time() - t
    candidates, kept, owned, sel = select(cfg, a.domain, by, passed)
    log(f"filter: {sel}")
    (out / "candidates.txt").write_text("\n".join(candidates) + "\n")
    (out / "kept.txt").write_text("\n".join(kept) + "\n")
    report: dict = {"domain": a.domain, "mode": "full" if a.full else "candidates", "select": sel}
    if not candidates and not a.full:
        (out / "report.json").write_text(json.dumps(report, indent=1))
        log("no candidates")
        return

    t = time.time()
    globs = module_globs(cfg, a.domain)
    covered: dict[str, set[int]] = collections.defaultdict(set)
    for c in by if a.full else candidates:
        if a.full and c not in passed:
            continue
        for f, ln in by[c]:
            if any(fnmatch.fnmatch(f, g) for g in globs):
                covered[f].add(ln)
    generate(cfg, a.domain, {f: sorted(v) for f, v in covered.items()}, a.workers, out)
    infos = mutants_and_lines()
    timings["generate"] = time.time() - t
    log(f"generate: {len(infos)} mutants")

    t = time.time()
    bad = clean_failures(sorted(set(candidates + kept + owned)), marks, a.workers, out)
    timings["clean"] = time.time() - t
    log(f"clean: {len(bad)} tests fail with no mutant live, left out: {sorted(bad)[:10]}")
    cands = [c for c in candidates if c not in bad]
    cand_set = set(cands)
    kept_ok = [k for k in kept if k not in bad]
    file_hash = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()[:12] for p in (ROOT / "tests").rglob("*.py")}

    # Stage A. Candidate mode: the candidates covering each mutant, with -x. A mutant in a hot module
    # stops at the first candidate that fails, and a mutant no candidate kills costs one candidate run
    # and never reaches the kept set (whose tests, scenarios among them, run about twice as long).
    # Only L is re-run without -x, to name every candidate that kills it; L comes out the same as
    # running A in full first. Full mode: every owned unit test covering the mutant, without -x (a
    # census), so each owned test's kills are known; stage A is its candidate slice.
    # A hang, or pytest unable to run (a mutant that renames a parametrized test, or breaks
    # collection), is a kill credited to every test that ran: the safe direction.
    t = time.time()
    first = sorted(set(owned) - bad) if a.full else cands
    jobs_a = {m: covering(first, by, i) for m, i in infos.items()}
    res_a = run_stage(
        "census" if a.full else "a",
        jobs_a,
        infos=infos,
        durations=passed,
        marks=marks,
        workers=a.workers,
        file_hash=file_hash,
        stop_first=not a.full,
    )
    timings["stage_a"] = time.time() - t
    credit = {m: credited(r, jobs_a[m]) for m, r in res_a.items()}
    k = sorted(m for m, ks in credit.items() if ks & cand_set)
    log(f"stage A: {dict(collections.Counter(r['status'] for r in res_a.values()))}; K={len(k)}")

    # Stage B: the kept tests, with -x. Candidate mode: the mutants in K. Full mode: every mutant no
    # kept test already killed in the census, so the survivors are known too.
    t = time.time()
    # Only a real failure counts here: a census run that errored credits every test it ran, and
    # stage B does not count an error as detected either.
    killed_by_kept_a = {m for m, ks in credit.items() if res_a[m]["status"] in ("killed", "timeout") and ks - cand_set}
    need_b = [m for m in infos if m not in killed_by_kept_a] if a.full else k
    jobs_b = {m: covering(kept_ok, by, infos[m]) for m in need_b}
    res_b = run_stage("b", jobs_b, infos=infos, durations=passed, marks=marks, workers=a.workers, file_hash=file_hash, stop_first=True)
    timings["stage_b"] = time.time() - t

    def kept_kills(m: str) -> bool:
        return m in killed_by_kept_a or (m in res_b and res_b[m]["status"] in ("killed", "timeout"))

    lost = sorted(m for m in k if not kept_kills(m))
    log(f"stage B: {dict(collections.Counter(r['status'] for r in res_b.values()))}; L={len(lost)}")

    # Candidate mode: L again without -x, to name every candidate that kills each. Anything but a
    # clean kill naming its tests credits every candidate that ran. Full mode: the census named them.
    t = time.time()
    if not a.full:
        res_l = run_stage(
            "a_full",
            {m: jobs_a[m] for m in lost},
            infos=infos,
            durations=passed,
            marks=marks,
            workers=a.workers,
            file_hash=file_hash,
            stop_first=False,
        )
        for m, r in res_l.items():
            credit[m] = credited(r, jobs_a[m]) or set(jobs_a[m])
    timings["stage_a_full"] = time.time() - t
    killers = {m: credit[m] & cand_set for m in lost}

    keep = greedy_cover({m: killers[m] for m in lost})
    keep_funcs = {func_of(i) for i in keep}
    items_by_func: dict[str, list[str]] = collections.defaultdict(list)
    for i in candidates:
        items_by_func[func_of(i)].append(i)
    # A candidate left out by the clean run is never deleted: mutation could not test it.
    keep_funcs |= {func_of(i) for i in candidates if i in bad}

    t = time.time()
    keepers = sorted(i for i in candidates if func_of(i) in keep_funcs and i not in bad)
    jobs_v = {m: covering(kept_ok + keepers, by, infos[m]) for m in lost}
    res_v = run_stage("verify", jobs_v, infos=infos, durations=passed, marks=marks, workers=a.workers, file_hash=file_hash, stop_first=True)
    timings["verify"] = time.time() - t
    v_lost = sorted(m for m, r in res_v.items() if r["status"] not in ("killed", "timeout"))
    # A mutant the keepers do not kill when run with the kept set (flaky, or order-dependent):
    # every candidate that killed it in stage A stays.
    for m in v_lost:
        keep_funcs |= {func_of(i) for i in killers[m]}
    delete_funcs = sorted(f for f in items_by_func if f not in keep_funcs)

    # Catch nothing: tests stage A ran against at least one mutant, credited with no kill. In
    # candidate mode only the candidates are judged; in full mode every owned unit test.
    ran_any = {x for ts in jobs_a.values() for x in ts}
    credited_any = {x for ks in credit.values() for x in ks}
    if not a.full:
        # Under -x a candidate listed after a mutant's first killer never ran against it. Each one
        # credited with nothing so far runs once more, without -x, against the mutants A killed
        # that it covers (L already ran in full).
        suspects = ran_any - credited_any
        lost_set = set(lost)
        jobs_c = {m: [x for x in jobs_a[m] if x in suspects] for m, r in res_a.items() if r["status"] == "killed" and m not in lost_set}
        jobs_c = {m: ts for m, ts in jobs_c.items() if ts}
        t = time.time()
        res_c = run_stage(
            "catch", jobs_c, infos=infos, durations=passed, marks=marks, workers=a.workers, file_hash=file_hash, stop_first=False
        )
        timings["catch_nothing"] = time.time() - t
        credited_any |= {x for m, r in res_c.items() for x in credited(r, jobs_c[m])}
    catch_nothing = sorted(ran_any - credited_any)
    # Behaviour nothing checks (full mode): mutants no test kills, by function. A mutant on lines
    # no runnable test covers is "no tests" in both stages and counts as a survivor too.
    survivors = (
        sorted(m for m in infos if not credit.get(m) and not kept_kills(m) and res_b.get(m, {}).get("status") != "error") if a.full else []
    )
    survivors_by_fn = by_function(survivors)

    ran_a = [r["ran"] for r in res_a.values() if r["ran"]]
    ran_b = [r["ran"] for r in res_b.values() if r["ran"]]
    report.update(
        {
            "mutants": len(infos),
            "stage_a": dict(collections.Counter(r["status"] for r in res_a.values())),
            "tests_per_mutant_a": round(sum(ran_a) / max(1, len(ran_a)), 1),
            "K": len(k),
            "stage_b": dict(collections.Counter(r["status"] for r in res_b.values())),
            "tests_per_mutant_b": round(sum(ran_b) / max(1, len(ran_b)), 1),
            "killed_by_kept": len(k) - len(lost),
            "L": len(lost),
            "left_out_by_clean_run": sorted(bad),
            "keep": keep,
            "keep_functions": sorted(keep_funcs),
            "delete_functions": delete_funcs,
            "verify_lost": v_lost,
            "stage_b_errors": {m: r["failed"] for m, r in res_b.items() if r["status"] == "error"},
            "catch_nothing": catch_nothing,
            "survivors_by_function": survivors_by_fn,
            "timings_s": {k_: round(v) for k_, v in timings.items()},
        }
    )
    (out / "report.json").write_text(json.dumps(report, indent=1))
    (out / "mutants.json").write_text(json.dumps({m: {**infos[m], "a": res_a.get(m), "b": res_b.get(m)} for m in infos}))
    judged = "every owned unit test" if a.full else "the candidates"
    lines = [
        f"# prune {a.domain}{' (full)' if a.full else ''}",
        "",
        f"- filter: {sel}",
        (
            f"- mutants: {len(infos)}; stage A ({'census' if a.full else '-x'}): {report['stage_a']}, "
            f"{report['tests_per_mutant_a']} tests per mutant; K = {len(k)}"
        ),
        (
            f"- stage B: {report['stage_b']}, {report['tests_per_mutant_b']} tests per mutant; "
            f"killed by the kept set {len(k) - len(lost)}/{len(k)}; L = {len(lost)}"
        ),
        f"- keep {len(keep_funcs)} candidate functions; delete {len(delete_funcs)} functions",
        f"- verify: lost {len(v_lost)}",
        f"- left out by the clean run: {len(bad)}",
        f"- catch nothing ({judged}): {len(catch_nothing)}",
        f"- surviving mutants: {len(survivors) if a.full else 'run with `full`'}"
        + (f" in {len(survivors_by_fn)} functions" if a.full else ""),
        f"- timings: {report['timings_s']}",
        "",
        "| kept test | mutants only it kills |",
        "|---|---|",
        *[f"| `{t_}` | {', '.join(ms[:4])}{' …' if len(ms) > 4 else ''} ({len(ms)}) |" for t_, ms in sorted(keep.items())],
        "",
        "## Deletable",
        "",
        *[f"- `{f}`" for f in delete_funcs],
        "",
        f"## Catch nothing: delete or fix ({judged}; ran against a mutant, killed none)",
        "",
        *[f"- `{x}` ({sum(1 for ts in jobs_a.values() if x in ts)} mutants)" for x in catch_nothing],
        "",
        "## Behaviour nothing checks: surviving mutants by function (missing assertions)",
        "",
        *(
            [f"- `{fn}`: {len(nums)} (#{', #'.join(nums)})" for fn, nums in survivors_by_fn.items()]
            if a.full
            else ["Candidate mode mutates only the candidates' lines; run `just prune <d> full`."]
        ),
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n")
    log("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
