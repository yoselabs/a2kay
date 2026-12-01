# ruff: noqa: INP001, T201 — a script: it reports on stdout and runs the frontend's own tools
"""Throwaway (a2kay-m41t): the mutation test of the compile-time claim.

Each mutation edits a copy of ``frontend/gen/openapi.json`` the way a wire-model change would, regenerates ``api.d.ts`` in a
scratch copy of ``frontend/`` and runs ``tsc`` there. A mutation the UI's code does not notice (tsc green) means the claim
"a contract change breaks the build" is false for that kind of change. The unmutated spec is the control: it must pass."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

ROOT = Path(__file__).resolve().parents[3]
Spec = dict[str, Any]


def schema(spec: Spec, name: str) -> Spec:
    node: Spec = spec["components"]["schemas"][name]
    return node


def rename_title(spec: Spec) -> None:
    props = schema(spec, "EntityRead")["properties"]
    props["name"] = props.pop("title")


def drop_truncated(spec: Spec) -> None:
    del schema(spec, "EntityMeta")["properties"]["truncated"]


def nullable_ref(spec: Spec) -> None:
    schema(spec, "EntityRow")["properties"]["ref"] = {"anyOf": [{"type": "string"}, {"type": "null"}]}


def rename_limit(spec: Spec) -> None:
    props = schema(spec, "graph_query_args")["properties"]
    props["max"] = props.pop("limit")


def drop_link_edge(spec: Spec) -> None:
    del schema(spec, "LinkRow")["properties"]["edge"]


MUTATIONS: dict[str, Callable[[Spec], None]] = {
    "control (no change)": lambda _: None,
    "rename field: EntityRead.title -> name": rename_title,
    "drop field: EntityMeta.truncated": drop_truncated,
    "drop field: LinkRow.edge": drop_link_edge,
    "make nullable: EntityRow.ref": nullable_ref,
    "rename request argument: graph_query limit -> max": rename_limit,
}


def tsc_passes(spec: Spec) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(
            ROOT / "frontend", work / "frontend", ignore=shutil.ignore_patterns("node_modules", "dist", "coverage", "gen"), symlinks=True
        )
        (work / "frontend" / "node_modules").symlink_to(ROOT / "frontend" / "node_modules")
        (work / "contract").mkdir()
        (work / "contract" / "openapi.json").write_text(json.dumps(spec), encoding="utf-8")
        gen = ROOT / "frontend" / "gen"
        generate = [
            str(gen / "node_modules" / ".bin" / "openapi-typescript"),
            str(work / "contract" / "openapi.json"),
            "-o",
            str(work / "frontend" / "api.d.ts"),
            "--default-non-nullable",
            "false",
        ]
        subprocess.run(generate, check=True, capture_output=True)
        run = subprocess.run(
            [str(ROOT / "frontend" / "node_modules" / ".bin" / "tsc"), "-p", str(work / "frontend")],
            capture_output=True,
            text=True,
            check=False,
        )
        return run.returncode == 0, run.stdout


def main() -> int:
    base: Spec = json.loads((ROOT / "frontend" / "gen" / "openapi.json").read_text(encoding="utf-8"))
    failed = False
    for name, mutate in MUTATIONS.items():
        spec = json.loads(json.dumps(base))
        mutate(spec)
        green, output = tsc_passes(spec)
        errors = output.count("error TS")
        control = name.startswith("control")
        verdict = "tsc green" if green else f"tsc red ({errors} errors)"
        print(f"{name}: {verdict}")
        failed = failed or (green != control)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
