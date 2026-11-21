# ruff: noqa: INP001, T201 — a script folder; the report goes to stdout
"""`just change-report`: every function changed against a base, its shape before and after, and its tests.

Per function whose body or signature differs from the base (default: `git merge-base main HEAD`,
the working tree included), print cc, branches, statements, fan-out and IO kinds on both sides,
and how many tests aim at it and reach it in the last `just lineage` index (`.lineage/index.json`).

A row is flagged when the change grows a function past a cap (docs/research/
test-merge-and-complexity.md §4). Growth only: the functions already over a cap pass until they
are touched in the wrong direction.

    cc      rises and ends above 10    (ruff's C901 stays the absolute ceiling at 12)
    fan-out rises and ends above 12    (p90 is 6; the hotspot functions sit at 15-24)
    io      gains a kind and ends with two or more (reported only: blind behind collaborators)

It reports and exits 0. `--strict` exits 1 on a cc or fan-out flag; `just check` does not pass
it (the 30-commit measurement behind that is in the research doc's §4 addendum).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from metrics import Shape, functions

CC_CAP = 10
FANOUT_CAP = 12
IO_CAP = 1
INDEX = Path(".lineage/index.json")


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def read_at(ref: str | None, path: str) -> str | None:
    """`path` at `ref`, or in the working tree when `ref` is None; None when it does not exist."""
    if ref is None:
        p = Path(path)
        return p.read_text(encoding="utf-8") if p.exists() else None
    r = git("show", f"{ref}:{path}")
    return r.stdout if r.returncode == 0 else None


def flags(old: Shape | None, new: Shape) -> tuple[list[str], list[str]]:
    """Gate flags (cc, fan-out) and report-only flags (io) for one changed function."""
    o_cc, o_fo, o_io = (old.cc, old.fanout, set(old.io)) if old else (0, 0, set())
    gate, note = [], []
    if new.cc > CC_CAP and new.cc > o_cc:
        gate.append(f"cc {o_cc}->{new.cc} > {CC_CAP}")
    if new.fanout > FANOUT_CAP and new.fanout > o_fo:
        gate.append(f"fan-out {o_fo}->{new.fanout} > {FANOUT_CAP}")
    gained = sorted(set(new.io) - o_io)
    if gained and len(new.io) > IO_CAP:
        note.append(f"io +{','.join(gained)} -> {','.join(new.io)}")
    return gate, note


def load_index() -> tuple[dict, str]:
    if not INDEX.exists():
        return {}, "no .lineage/index.json: run `just lineage` for the test columns"
    data = json.loads(INDEX.read_text(encoding="utf-8"))
    rev = data.get("rev", "?")
    behind = git("rev-list", "--count", f"{rev}..HEAD")
    age = f"{behind.stdout.strip()} commits behind HEAD" if behind.returncode == 0 else "rev unknown here"
    return data["functions"], f"index {rev[:8]} ({age})"


def delta(a: int | None, b: int) -> str:
    return f"{b}" if a is None or a == b else f"{a}->{b}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--base", help="the ref to compare against (default: merge-base of main and HEAD)")
    ap.add_argument("--head", help="the ref to compare (default: the working tree)")
    ap.add_argument("--strict", action="store_true", help="exit 1 on a cc or fan-out flag")
    ap.add_argument("--quiet", action="store_true", help="print flagged rows and the summary only")
    a = ap.parse_args()
    t0 = time.time()
    base = a.base
    if base is None:
        mb = git("merge-base", "main", "HEAD")
        if mb.returncode != 0:
            print("change-report: no merge-base with main; nothing to compare")
            return 0
        base = mb.stdout.strip()
    diff_args = [base, a.head] if a.head else [base]
    changed = [p for p in git("diff", "--name-only", *diff_args, "--", "src").stdout.split() if p.endswith(".py")]
    index, index_note = load_index()

    rows, n_gate = [], 0
    for path in changed:
        old_fns = functions(read_at(base, path))
        new_fns = functions(read_at(a.head, path))
        for q, new in new_fns.items():
            old = old_fns.get(q)
            if old is not None and old.src_hash == new.src_hash:
                continue
            gate, note = flags(old, new)
            n_gate += bool(gate)
            rows.append((path, q, old, new, gate, note, index.get(f"{path}::{q}")))

    if rows and not a.quiet:
        print(f"{'':4} {'function':60} {'cc':>7} {'br':>7} {'st':>7} {'fo':>7} {'aimed':>5} {'reach':>5}  io")
    for path, q, old, new, gate, note, ix in rows:
        if a.quiet and not gate:
            continue
        mark = "FLAG" if gate else ("note" if note else "")
        name = f"{path.removeprefix('src/a2kay/')}::{q}"
        aimed = str(ix["aimed"]) if ix else "-"
        reach = str(ix["reach_unit"] + ix["reach_scen"]) if ix else "-"
        io = ",".join(new.io) or "-"
        print(
            f"{mark:4} {name[-60:]:60} {delta(old and old.cc, new.cc):>7} {delta(old and old.branches, new.branches):>7} "
            f"{delta(old and old.stmts, new.stmts):>7} {delta(old and old.fanout, new.fanout):>7} {aimed:>5} {reach:>5}  {io}"
            + (f"  [{'; '.join(gate + note)}]" if gate or note else "")
        )
    if not a.quiet:
        print("aimed: tests whose act target is the function. reach: unit tests + scenarios that run it.")
    print(
        f"change-report: base {base[:8]}, {len(changed)} files, {len(rows)} changed functions, "
        f"{n_gate} over a cap, {index_note}, {time.time() - t0:.2f}s"
    )
    return 1 if a.strict and n_gate else 0


if __name__ == "__main__":
    sys.exit(main())
