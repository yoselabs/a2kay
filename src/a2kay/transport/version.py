"""a2kay's build identity + the attach-time version-skew handshake (owner bridge §5).

The always-on server is long-lived: it can outlive a ``git pull`` in its checkout.
A plain package version (``"0.1.0"``) is static across commits and cannot express
that skew, so the server advertises an **orderable** identity — the package version
plus a git *commit count* (a monotonic clock under append-only history) and the
short sha for a human::

    0.1.0+158.g8d2c874

A client compares its own identity against the server's advertised
``serverInfo.version`` at attach time. When the client is **provably newer** (a
strictly higher commit count) the server predates the client's code, so the client
REFUSES to attach and tells the human to restart the server — never auto-restarting
a server other sessions may be attached to. Skew we cannot decide (a git-less
installed wheel not stamped at build, on either side, an equal identity, or a client that is *behind* the
server) attaches: we only ever refuse on a proven-newer client, so no one is locked
out. Git-level only — uncommitted working-tree edits are not detected.
"""

from __future__ import annotations

import functools
import os
import re
from pathlib import Path

from lean_wire import is_empty

# ``+<count>.g<sha>`` local segment; the count is the orderable clock.
_LOCAL_RE = re.compile(r"\+(\d+)\.g[0-9a-f]+", re.IGNORECASE)


class ServerVersionSkewError(RuntimeError):
    """The attached server runs OLDER code than this client — restart it, don't attach."""


def build_identity(package: Path | None = None) -> str:
    """``{__version__}+{count}.g{shortsha}`` in a checkout or a stamped image; bare ``{__version__}`` otherwise.

    Runs ``git`` against a2kay's own source tree (not the process cwd), so the
    identity reflects the code that is actually loaded. The count and the sha cover only
    commits that change ``package`` (default: the ``a2kay`` package), so a commit touching
    only docs, specs or the issue tracker leaves the identity unchanged. Any git failure — an
    installed wheel with no ``.git``, git missing from ``PATH`` — degrades to the
    identity stamped at image build (``A2KAY_BUILD_COUNT`` and ``A2KAY_BUILD_COMMIT``), and
    without those to the bare package version, which makes skew undecidable (and thus
    tolerated).

    The default is computed once per process: a long-lived server advertises the code it
    loaded, not the code on disk after a later ``git pull``. An explicit ``package`` is
    computed on every call.
    """
    if package is None:
        return _own_identity()
    return _identity(package)


@functools.cache
def _own_identity() -> str:
    return _identity(Path(__file__).resolve().parents[1])


def _identity(root: Path) -> str:
    import a2kay  # noqa: PLC0415 — read the version lazily to avoid an import-time cost

    base = a2kay.__version__
    try:
        import git_porcelain as git  # noqa: PLC0415

        # Only commits that change the package: a docs, spec or tracker commit leaves a
        # running server current. One process: the count is the number of lines, the
        # newest sha the first.
        lines = git.run_git(root, "rev-list", "--abbrev-commit", "HEAD", "--", ".").split()
    except Exception:  # noqa: BLE001 — any git shortfall ⇒ the identity stamped at build
        return _built_identity(base)
    if not lines:
        return base
    return f"{base}+{len(lines)}.g{lines[0]}"


def _built_identity(base: str) -> str:
    """The identity an image was stamped with at build, or bare ``base`` when it was not.

    An image carries no ``.git`` (ADR 0065 decision 7): its build passes the same two parts the
    repository would give — ``A2KAY_BUILD_COUNT`` (commits touching ``src/a2kay``) and
    ``A2KAY_BUILD_COMMIT`` (the newest such commit's short sha) — so skew stays decidable.
    """
    count = os.environ.get("A2KAY_BUILD_COUNT")
    commit = os.environ.get("A2KAY_BUILD_COMMIT")
    if count is None or commit is None or is_empty(count) or is_empty(commit):
        return base
    return f"{base}+{count}.g{commit}"


def _commit_count(identity: str | None) -> int | None:
    """The orderable commit count in ``identity``, or ``None`` when absent/undecidable."""
    if not identity:
        return None
    match = _LOCAL_RE.search(identity)
    return int(match.group(1)) if match else None


def check_attach_version(client_identity: str, server_identity: str | None) -> None:
    """Refuse to attach when this client is provably newer than the server.

    Raises :class:`ServerVersionSkewError` iff the client's git commit count is strictly
    higher than the server's — the server predates the client's code. An equal,
    older, or undecidable identity (a bare version on either side, or no advertised
    version) returns cleanly: we never lock out a git-less install or a client that
    is behind the server.
    """
    client_n = _commit_count(client_identity)
    server_n = _commit_count(server_identity)
    if client_n is None or server_n is None:
        return
    if client_n > server_n:
        msg = (
            f"this client is a2kay {client_identity} but the running server is "
            f"{server_identity} — the server predates your code. Restart the a2kay "
            f"server to pick up your changes (it is not auto-restarted because other "
            f"sessions may be attached to it)."
        )
        raise ServerVersionSkewError(msg)


__all__ = ["ServerVersionSkewError", "build_identity", "check_attach_version"]
