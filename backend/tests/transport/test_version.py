from __future__ import annotations

from pathlib import Path

import a2kay
from a2kay.transport.version import _dependency_files, _frontend_dirs

_REPO = Path(__file__).resolve().parents[3]


def _identity_paths() -> set[str]:
    package = Path(a2kay.__file__).resolve().parent
    paths = (package, *_dependency_files(package), *_frontend_dirs(package))
    return {p.relative_to(_REPO).as_posix() for p in paths}


def test_the_image_workflow_counts_the_paths_the_checkout_identity_counts() -> None:
    workflow = (_REPO / ".github" / "workflows" / "image.yml").read_text(encoding="utf-8")
    for flag in ("--count", "--abbrev-commit -1"):
        line = next(ln for ln in workflow.splitlines() if "git rev-list" in ln and flag in ln)
        stamped = set(line.split(" -- ", 1)[1].rstrip(')"').split())
        assert stamped == _identity_paths(), f"image.yml rev-list {flag} names other paths than build_identity"
