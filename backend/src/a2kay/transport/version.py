from __future__ import annotations

import functools
import hashlib
import os
import re
from pathlib import Path

from lean_wire import is_empty

_LOCAL_RE = re.compile(r"\+(\d+)\.g[0-9a-f]+", re.IGNORECASE)
_LOCK_RE = re.compile(r"\.l([0-9a-f]{8})(?:\b|$)", re.IGNORECASE)


class ServerVersionSkewError(RuntimeError):
    pass


def build_identity(package: Path | None = None) -> str:
    if package is None:
        return _own_identity()
    return _identity(package)


@functools.cache
def _own_identity() -> str:
    return _identity(Path(__file__).resolve().parents[1])


def _identity(root: Path) -> str:
    import a2kay  # noqa: PLC0415

    base = a2kay.__version__
    try:
        import git_porcelain as git  # noqa: PLC0415

        lines = git.run_git(
            root,
            "rev-list",
            "--abbrev-commit",
            "HEAD",
            "--",
            ".",
            *(str(p) for p in (*_dependency_files(root), *_frontend_dirs(root))),
            ambient=os.environ,
        ).split()
    except Exception:  # noqa: BLE001
        return _built_identity(base)
    if not lines:
        return base
    return f"{base}+{len(lines)}.g{lines[0]}{_lock_suffix(root)}"


def _dependency_files(root: Path) -> list[Path]:
    repo = root.parents[1] if len(root.parents) > 1 else root
    return [p for p in (repo / "uv.lock", repo / "pyproject.toml") if p.is_file()]


def _frontend_dirs(root: Path) -> list[Path]:
    repo = root.parents[1] if len(root.parents) > 1 else root
    return [p for p in (repo.parent / "frontend",) if p.is_dir()]


def _lock_suffix(root: Path) -> str:
    lock = next((p for p in _dependency_files(root) if p.name == "uv.lock"), None)
    return f".l{hashlib.sha256(lock.read_bytes()).hexdigest()[:8]}" if lock else ""


def _built_identity(base: str) -> str:
    count = os.environ.get("A2KAY_BUILD_COUNT")
    commit = os.environ.get("A2KAY_BUILD_COMMIT")
    if count is None or commit is None or is_empty(count) or is_empty(commit):
        return base
    return f"{base}+{count}.g{commit}"


def _commit_count(identity: str | None) -> int | None:
    if not identity:
        return None
    match = _LOCAL_RE.search(identity)
    return int(match.group(1)) if match else None


def _lock_hash(identity: str | None) -> str | None:
    match = _LOCK_RE.search(identity or "")
    return match.group(1).lower() if match else None


def check_attach_version(client_identity: str, server_identity: str | None) -> None:
    client_n = _commit_count(client_identity)
    server_n = _commit_count(server_identity)
    if client_n is None or server_n is None:
        return
    client_lock, server_lock = _lock_hash(client_identity), _lock_hash(server_identity)
    if client_n == server_n and client_lock and server_lock and client_lock != server_lock:
        msg = (
            f"this client is a2kay {client_identity} but the running server is "
            f"{server_identity} — the dependency lock (uv.lock) differs, so the server runs "
            f"other dependencies than your checkout. Reinstall (`just install-owner`) and restart the a2kay "
            f"server (it is not auto-restarted because other sessions may be attached to it)."
        )
        raise ServerVersionSkewError(msg)
    if client_n > server_n:
        msg = (
            f"this client is a2kay {client_identity} but the running server is "
            f"{server_identity} — the server predates your code. Restart the a2kay "
            f"server to pick up your changes (it is not auto-restarted because other "
            f"sessions may be attached to it)."
        )
        raise ServerVersionSkewError(msg)


__all__ = ["ServerVersionSkewError", "build_identity", "check_attach_version"]
