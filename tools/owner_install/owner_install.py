# ruff: noqa: INP001, T201 — a tool folder; the report goes to stdout
"""The owner's a2kay install, one tool with two commands (a2kay-spf5, a2kay-p0h0.100). See README.md beside this file.

    python3 tools/owner_install/owner_install.py install [--dry-run]
    python3 tools/owner_install/owner_install.py verify [--root DIR] [--dry-run]
    python3 tools/owner_install/owner_install.py vault [--agents-dir DIR]

``install``: a2kay as the owner's uv tool with exactly the versions uv.lock pins. `uv tool install` alone resolves afresh and ignores
uv.lock (the Mac's server ran onnxruntime 1.31.0 while the gate tested 1.20.1), so the lock's pins go in as constraints. Run it from the
checkout, again after each pull (``update.sh`` does).

``verify``: the archive gate's frozen reinstall. ``git archive`` the commit, run this against the unpacked tree (no `.git` needed): it
builds a throwaway venv holding the versions uv.lock pins, installs the archived project into it, then compares the venv's distributions
with the lock through ``a2kay.core.lock_drift.check`` (the comparison ``a2kay doctor`` uses). It never touches the owner's uv tool,
vault, config or jobs: everything lives under one temp dir. The desktop extra (macOS-only PyObjC) is left out so it runs anywhere.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
#: The Python project (pyproject.toml, uv.lock, .python-version, src/) inside a checkout or an archive of it.
BACKEND = "backend"
UI_CHECK = (
    "import sys; from a2kay.transport.ui_static import ui_root; "
    "sys.exit(0 if (ui_root() / 'index.html').is_file() else 'no ui_root index.html')"
)


def export_pins(output: Path, *extra: str) -> list[str]:
    """The export of uv.lock's pins (--frozen: the lock as it is, never re-locked; no hashes, no dev group, no project itself)."""
    return [
        "uv",
        "export",
        "--project",
        BACKEND,
        "--frozen",
        "--quiet",
        "--no-hashes",
        "--no-dev",
        "--no-emit-project",
        *extra,
        "--output-file",
        str(output),
    ]


def python_pin(root: Path) -> str:
    """The interpreter the gate tests (.python-version): without it uv picks the newest one installed (3.14 on the Mac)."""
    return (root / BACKEND / ".python-version").read_text(encoding="utf-8").strip()


def install_commands(constraints: Path) -> tuple[list[str], list[str]]:
    """The export of the lock's pins, then the uv tool install that takes them as constraints."""
    install = [
        "uv",
        "tool",
        "install",
        "--quiet",
        "--reinstall",
        "--python",
        python_pin(ROOT),
        "--editable",
        f"./{BACKEND}[desktop]",
        "--constraints",
        str(constraints),
    ]
    return export_pins(constraints, "--extra", "desktop"), install


def verify_commands(root: Path, work: Path) -> list[list[str]]:
    """The disposable venv, the lock's pins as requirements, the pinned install, then the project itself."""
    venv, pins = work / "venv", work / "pins.txt"
    interpreter = str(venv / "bin" / "python")
    return [
        ["uv", "venv", "--quiet", "--python", python_pin(root), str(venv)],
        export_pins(pins),
        ["uv", "pip", "install", "--quiet", "--python", interpreter, "--requirement", str(pins)],
        # The wheel carries the UI the build copied in (tools/build_static.py): the archive has no copy, it is not committed.
        [sys.executable, str(root / "tools" / "build_static.py")],
        ["uv", "pip", "install", "--quiet", "--python", interpreter, "--no-deps", str(root / BACKEND)],
        # The installed build serves the UI it carries (a2kay-bde0.3): run from outside the tree (-I), so only the wheel counts.
        [interpreter, "-I", "-c", UI_CHECK],
    ]


def installed_in(venv: Path) -> dict[str, str]:
    """The disposable environment's distributions by lock spelling, read from outside it."""
    out = subprocess.run(
        ["uv", "pip", "list", "--python", str(venv / "bin" / "python"), "--format", "json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return {row["name"].lower().replace("_", "-").replace(".", "-"): row["version"] for row in json.loads(out)}


def verdict(root: Path, installed: Mapping[str, str]) -> tuple[bool, str]:
    """(ok, summary): the installed set against the archived tree's own lock, by core.lock_drift."""
    sys.path.insert(0, str(root / BACKEND / "src"))
    from a2kay.core import lock_drift  # noqa: PLC0415 — the archived tree's own copy, found after the path edit

    result = lock_drift.check(root / BACKEND / "uv.lock", installed=lambda: installed)
    return result.state == "ok", result.summary()


LOGIN_ITEM_LABEL = "dev.a2kay.menubar"


def owner_vault(agents_dir: Path) -> tuple[str | None, str]:
    """(vault, why not): ``$A2KAY_VAULT``, else the login item's own ``A2KAY_VAULT`` read from its launchd plist; never a guessed path."""
    if env := os.environ.get("A2KAY_VAULT"):
        return env, ""
    plist = agents_dir / f"{LOGIN_ITEM_LABEL}.plist"
    if not plist.is_file():
        return None, f"$A2KAY_VAULT is unset and {plist} does not exist"
    try:
        found = plistlib.loads(plist.read_bytes()).get("EnvironmentVariables", {}).get("A2KAY_VAULT")
    except (plistlib.InvalidFileException, ValueError, OSError) as exc:
        return None, f"$A2KAY_VAULT is unset and {plist} is unreadable: {exc}"
    if not found:
        return None, f"$A2KAY_VAULT is unset and {plist} sets no A2KAY_VAULT"
    return str(found), ""


def vault(args: argparse.Namespace) -> int:
    found, why = owner_vault(args.agents_dir)
    if found is None:
        print(f"owner_install: no owner vault: {why}", file=sys.stderr)
        return 1
    print(found)
    return 0


def _run_all(commands: Sequence[Sequence[str]], cwd: Path) -> int:
    for command in commands:
        code = subprocess.run(command, cwd=cwd, check=False).returncode
        if code != 0:
            return code
    return 0


def install(args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        commands = install_commands(Path(tmp) / "constraints.txt")
        if args.dry_run:
            for command in commands:
                print(shlex.join(command))
            return 0
        code = _run_all(commands, ROOT)
    if code == 0:
        print("install-owner: the a2kay uv tool holds the versions in uv.lock")
    return code


def verify(args: argparse.Namespace) -> int:
    root: Path = args.root.resolve()
    with tempfile.TemporaryDirectory(prefix="a2kay-frozen-") as tmp:
        commands = verify_commands(root, Path(tmp))
        if args.dry_run:
            for command in commands:
                print(shlex.join(command))
            return 0
        if (code := _run_all(commands, root)) != 0:
            return code
        ok, summary = verdict(root, installed_in(Path(tmp) / "venv"))
    print(f"frozen-reinstall: {summary}")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="owner_install.py", description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("install", help="the owner's uv tool at the versions uv.lock pins")
    _ = one.add_argument("--dry-run", action="store_true", help="print the two commands and run nothing")
    one.set_defaults(run=install)
    two = commands.add_parser("verify", help="the archive gate's frozen reinstall into a disposable venv")
    _ = two.add_argument("--root", type=Path, default=ROOT, help="the archived tree (default: this checkout)")
    _ = two.add_argument("--dry-run", action="store_true", help="print the commands and run nothing")
    two.set_defaults(run=verify)
    three = commands.add_parser("vault", help="print the owner's vault: $A2KAY_VAULT, else the login item's own setting")
    _ = three.add_argument(
        "--agents-dir", type=Path, default=Path.home() / "Library" / "LaunchAgents", help="where the login item's plist lives"
    )
    three.set_defaults(run=vault)
    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
