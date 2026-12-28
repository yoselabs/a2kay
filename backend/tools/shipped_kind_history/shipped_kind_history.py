# ruff: noqa: INP001, T201, E402 — a script: it reports on stdout and imports the package after fixing sys.path
"""Regenerate ``src/a2kay_migrations/ontology/shipped_kinds.json``: the digest of every version of each shipped kind file (ADR 0088).

Run ``uv run python tools/shipped_kind_history/shipped_kind_history.py`` from ``backend/`` after any change to a kind file under
``bootstrap/core/ontology`` or ``bootstrap/plugins/*/ontology``;
``tests/a2kay_migrations/test_shipped_kinds.py`` fails until the table holds the working tree's version. It reads git history
(``--follow``, so a renamed kind keeps its past) and writes oldest first; a version the working tree holds that is not committed
yet is appended, so the table can be made before the commit.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # backend/
REPO = ROOT.parent  # git paths (`git show <sha>:<path>`) are the repository's
sys.path.insert(0, str(ROOT / "src"))

from a2kay.bootstrap.install import _text_digest
from a2kay_migrations.ontology.shipped_kinds import TABLE

BOOTSTRAP = "src/a2kay/bootstrap"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, check=True, capture_output=True, text=True).stdout


def _shipped_files() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for yml in sorted((ROOT / BOOTSTRAP).glob("core/ontology/*.yml")) + sorted((ROOT / BOOTSTRAP).glob("plugins/*/ontology/*.yml")):
        found[yml.name] = yml
    return found


def _history(path: Path) -> list[str]:
    rel = path.relative_to(REPO).as_posix()
    digests: list[str] = []
    for line in reversed(_git("log", "--follow", "--name-status", "--format=commit %H", "-M", "--", rel).split("commit ")[1:]):
        sha, *rows = line.strip().splitlines()
        for row in filter(None, rows):
            status, *names = row.split("\t")
            if status == "D":
                continue
            show = subprocess.run(["git", "show", f"{sha}:{names[-1]}"], cwd=REPO, capture_output=True, text=True, check=False)
            if show.returncode == 0 and (digest := _text_digest(show.stdout)) and digest not in digests:
                digests.append(digest)
    return digests


def main() -> None:
    table: dict[str, list[str]] = {}
    for name, path in _shipped_files().items():
        digests = _history(path)
        if (now := _text_digest(path.read_text(encoding="utf-8"))) and now not in digests:
            digests.append(now)
        for kept in TABLE.get(name, []):  # a digest once listed is never dropped
            if kept not in digests:
                digests.insert(0, kept)
        table[name] = digests
    for name, kept in TABLE.items():  # a kind file removed from the tree keeps its digests: a vault copy is still a shipped version
        table.setdefault(name, kept)
    out = ROOT / "src" / "a2kay_migrations" / "ontology" / "shipped_kinds.json"
    out.write_text(json.dumps(table, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}: {sum(map(len, table.values()))} versions of {len(table)} kind files")


if __name__ == "__main__":
    main()
