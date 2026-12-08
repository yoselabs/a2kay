"""Does the running environment hold the versions ``uv.lock`` pins? (a2kay-spf5)

The gate and the evals run the locked set; an install that resolves afresh runs another
(onnxruntime 1.31.0 on the owner's Mac while the lock said 1.20.1). This names every
installed distribution whose version the lock does not pin, so the difference is read off
the server's startup log, its ``/healthz`` and ``a2kay status`` instead of found by a bug.

Only a checkout has a ``uv.lock`` beside the code (an editable install, the owner's Mac). The
container image installs from the lock by construction and ships none: its verdict is
``unchecked``, not a failure. A locked package that is not installed is no difference (a dev
tool, a marker that does not apply, an extra); a package with several locked versions (one per
platform) matches any of them; the project itself is editable and has no locked version.
"""

from __future__ import annotations

import functools
import tomllib
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypedDict, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

#: The one command that makes the environment the locked set (justfile, tools/owner_install/owner_install.py).
FIX = "just install-owner"


class _Package(TypedDict, total=False):
    """The members of a ``[[package]]`` row of ``uv.lock`` this module reads."""

    name: str
    version: str
    source: dict[str, object]


@dataclass(frozen=True)
class Mismatch:
    name: str
    installed: str
    locked: tuple[str, ...]

    def describe(self) -> str:
        return f"{self.name} {self.installed} installed, {' or '.join(self.locked)} locked"


@dataclass(frozen=True)
class LockDrift:
    """The verdict: ``ok`` (every installed pin matches), ``drift`` (some do not), ``unchecked`` (no lock to read)."""

    state: Literal["ok", "drift", "unchecked"]
    mismatches: tuple[Mismatch, ...]
    pins: int = 0

    def summary(self) -> str:
        match self.state:
            case "ok":
                return f"environment matches uv.lock ({self.pins} pins)"
            case "drift":
                named = "; ".join(m.describe() for m in self.mismatches)
                return f"environment differs from uv.lock: {named}; reinstall the locked set with `{FIX}`"
            case _:
                return "environment not checked: no uv.lock beside the code (an image installs from the lock)"

    def to_json(self) -> dict[str, object]:
        body: dict[str, object] = {"state": self.state}
        if self.mismatches:
            body["differs"] = [m.describe() for m in self.mismatches]
        return body


def find_lock(module_file: Path | None = None) -> Path | None:
    """The ``uv.lock`` of the checkout this code runs from (``<root>/src/a2kay/core/<file>``), else ``None``."""
    here = module_file if module_file is not None else Path(__file__)
    root = here.parents[3]
    lock = root / "uv.lock"
    return lock if lock.is_file() and (root / "pyproject.toml").is_file() else None


def installed_versions() -> dict[str, str]:
    """Every installed distribution's version, by name as the lock spells it (lowercase, ``-``)."""
    return {
        name.lower().replace("_", "-").replace(".", "-"): dist.version
        for dist in metadata.distributions()
        if (name := dist.metadata["Name"]) is not None
    }


def check(lock: Path | None, *, installed: Callable[[], Mapping[str, str]] = installed_versions) -> LockDrift:
    """Compare ``installed`` with the pins in ``lock``; an unreadable or absent lock is ``unchecked``."""
    if lock is None:
        return LockDrift("unchecked", ())
    try:
        packages = cast("list[_Package]", tomllib.loads(lock.read_text(encoding="utf-8")).get("package", []))
    except (OSError, tomllib.TOMLDecodeError):
        return LockDrift("unchecked", ())
    pinned: dict[str, set[str]] = {}
    for package in packages:
        source = package.get("source", {})
        if "version" in package and "editable" not in source and "virtual" not in source:
            pinned.setdefault(package["name"], set()).add(package["version"])
    have = installed()
    mismatches = tuple(
        Mismatch(name, have[name], tuple(sorted(versions)))
        for name, versions in sorted(pinned.items())
        if name in have and have[name] not in versions
    )
    return LockDrift("drift" if mismatches else "ok", mismatches, len(pinned))


@functools.cache
def current() -> LockDrift:
    """This process's verdict, read once (the lock is 600 KB; the environment does not change under a running server)."""
    return check(find_lock())
