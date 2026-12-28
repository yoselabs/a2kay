"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import argparse
import subprocess
import sys
from typing import TYPE_CHECKING, TypedDict, cast

from a2kay.cli.commands import OWN_COMMANDS, own_args
from a2kay.cli.run_server import run_bridge, run_fastmcp_serve, run_health, run_models, run_snippet
from a2kay.cli.run_update import run_owner_update
from a2kay.cli.run_vault import run_admin_reid, run_init, run_knowledge, run_vault_guard
from a2kay.core.ports import DEFAULT_PORT

if TYPE_CHECKING:
    from http.client import HTTPResponse
    from pathlib import Path

    from launchd_agent import Launchctl


#: How long `a2kay status` waits for the server's MCP handshake. Unbounded, a server that accepts the
#: connection and never answers (held at a startup stage, wedged) hung status, and a test run, forever.
STATUS_PROBE_TIMEOUT_S = 10.0

# The global flags that take a value, so `a2kay --vault X doctor` names `doctor`, not `X`.
_VALUE_FLAGS = frozenset({"--vault", "--config", "--instance"})


def _subcommand(argv: list[str]) -> str | None:
    """The CLI subcommand — the first token that is neither a flag nor a flag's value.

    ``serve`` / ``status`` / ``snippet`` are handled here natively (all but
    ``serve`` open no store); every other command is a router verb, dispatched to the
    native verb CLI (:func:`a2kay.cli.verbs.main`).
    """
    skip = False
    for tok in argv:
        if skip:
            skip = False
        elif tok in _VALUE_FLAGS:
            skip = True
        elif not tok.startswith("-"):
            return tok
    return None


def _verb_after(argv: list[str], word: str) -> str | None:
    """The first token after ``word`` that is not a flag (``admin`` -> its verb)."""
    rest: list[str] = argv[argv.index(word) + 1 :] if word in argv else []
    return next((tok for tok in rest if not tok.startswith("-")), None)


_Coverage = TypedDict("_Coverage", {"embedded": int, "pending": int, "percent": float, "pass": int, "skipped": int})


def _search_coverage(host: str, port: int) -> str | None:
    """The one-line embedding coverage from the server's ``/healthz`` (ADR 0073), or None when it says none yet."""
    import json  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with cast("HTTPResponse", opener.open(f"http://{host}:{port}/healthz", timeout=5)) as reply:
            body = json.loads(reply.read().decode())
        c = cast("_Coverage", body["search"]["coverage"])
        text = f"search: {c['embedded']} of {c['embedded'] + c['pending']} chunks embedded ({c['percent']}%), pass {c['pass']}"
        return text + (f", {c['skipped']} skipped by embed_skip" if c["skipped"] else "")
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _run_status(argv: list[str]) -> None:
    """Report whether a shared a2kay server is reachable — the legible 'start a2kay first'.

    Because a session attaches to the server directly, a down server surfaces to
    Claude Code as an opaque ``-32000``. This is the human-facing diagnostic: it
    probes the agent surface and either confirms the server (and version) or prints
    the exact command to start one. A newer local checkout than the running server
    is reported as a restart-needed skew (owner bridge §5).
    """
    import argparse  # noqa: PLC0415
    import asyncio  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core import lock_drift  # noqa: PLC0415
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from a2kay.core.vault.vault_format import VAULT_FORMAT, format_problem, read_format  # noqa: PLC0415
    from a2kay.transport.endpoint import connect  # noqa: PLC0415
    from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay status", description=OWN_COMMANDS["status"])
    parser.add_argument("--vault", type=Path, default=None, help="the vault to report on (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    args = parser.parse_args(own_args(argv, "status"))
    url = f"http://{args.host}:{args.port}/mcp/"
    layout = VaultLayout.resolve("default", args.vault)
    # The vault's format first: a server that refused the vault is not up, and this says why (ADR 0051).
    recorded = read_format(layout.vault_root)
    print(f"a2kay: vault format {recorded if recorded is not None else 'not recorded'}, this a2kay reads {VAULT_FORMAT}")
    problem = format_problem(recorded)
    if problem is not None:
        print(f"a2kay: {problem}", file=sys.stderr)

    async def _probe() -> str | None:
        client = connect(url)
        async with client:
            info = getattr(client.initialize_result, "serverInfo", None)
            return getattr(info, "version", None)

    try:
        advertised = asyncio.run(asyncio.wait_for(_probe(), STATUS_PROBE_TIMEOUT_S))
    except Exception as exc:  # any connect/attach failure, or a server that accepts and never answers ⇒ no reachable server
        print(
            f"a2kay: no server reachable at {url} ({type(exc).__name__}) — start one with:\n"
            f"    a2kay serve --transport http --port {args.port}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
    print(f"a2kay: server up at {url} (version {advertised})")
    coverage = _search_coverage(args.host, args.port)
    if coverage is not None:
        print(f"a2kay: {coverage}")
    from a2kay.services.history.sync import alert_text, read_status_for_surface  # noqa: PLC0415

    history = read_status_for_surface(layout.history_status_path)
    print(f"a2kay: history {history.state}" + (f", {history.unpushed} not pushed" if history.unpushed else ""))
    for alert in history.alerts:
        print(f"a2kay: {alert_text(alert)}")
    drift = lock_drift.current()
    print(f"a2kay: {drift.summary()}", file=sys.stderr if drift.state == "drift" else sys.stdout)
    if problem is not None or drift.state == "drift":
        raise SystemExit(1)
    try:
        check_attach_version(build_identity(), advertised)
    except ServerVersionSkewError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _run_owner_login_item(argv: list[str]) -> None:
    """Install/remove/report the macOS LaunchAgent that keeps the owner app always-on.

    GUI-free (no ``rumps``): it renders + loads a per-user LaunchAgent that launches the
    menu-bar supervisor at login with ``KeepAlive``, so a reboot/logout no longer leaves
    every session hitting ``-32000`` for a missing daemon. The login item runs the menu bar
    under the interpreter a2kay is installed in, pinned to ``--vault``.
    """
    from pathlib import Path  # noqa: PLC0415

    from a2kay.owner.login_item import LoginItemError  # noqa: PLC0415 — only this verb pays for it

    parser = argparse.ArgumentParser(prog="a2kay owner-login-item", description=OWN_COMMANDS["owner-login-item"])
    parser.add_argument(
        "action",
        choices=["install", "uninstall", "status", "stop", "start", "vault"],
        help="install and load it, remove it, report it, pause (stop) / resume (start) the server, or print the vault it serves",
    )
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--vault", default=None, help="vault to serve (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--inbox", default=None, help="folder the adopt-inbox sweep copies into the vault (off when absent)")
    args = parser.parse_args(own_args(argv, "owner-login-item"))

    agents_dir = Path.home() / "Library" / "LaunchAgents"

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    try:
        _owner_login_item_action(args, agents_dir, run)
    except LoginItemError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _owner_login_item_action(args: argparse.Namespace, agents_dir: Path, run: Launchctl) -> None:
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core.vault.config_home import default_vault_root  # noqa: PLC0415
    from a2kay.owner import login_item as li  # noqa: PLC0415

    if args.action == "install":
        vault_root = Path(args.vault) if args.vault else default_vault_root()
        inbox_dir = Path(args.inbox).expanduser() if args.inbox else None
        path = li.install(instance=args.instance, vault_root=vault_root, agents_dir=agents_dir, run_launchctl=run, inbox_dir=inbox_dir)
        print(f"a2kay: login item installed and loaded → {path}")
    elif args.action == "vault":
        print(li.owner_vault(instance=args.instance, agents_dir=agents_dir))
    elif args.action == "stop":
        li.stop(instance=args.instance, agents_dir=agents_dir, run_launchctl=run)
        print("a2kay: login item stopped; `a2kay owner-login-item start` resumes the server")
    elif args.action == "start":
        li.start(instance=args.instance, agents_dir=agents_dir, run_launchctl=run)
        print("a2kay: login item started")
    elif args.action == "uninstall":
        removed = li.uninstall(instance=args.instance, agents_dir=agents_dir, run_launchctl=run)
        print("a2kay: login item removed" if removed else "a2kay: no login item to remove")
    else:
        st = li.status(instance=args.instance, agents_dir=agents_dir, run_launchctl=run)
        print(f"a2kay: login item {st.label}: installed={st.installed} loaded={st.loaded} ({st.plist_path})")


def main(argv: list[str] | None = None) -> None:
    """Run the a2kay CLI, or a2kay's own FastMCP server for ``serve``.

    Any ``a2kay serve`` is served by a2kay's FastMCP path — public listener +
    co-resident loopback-TCP spoke. ``status`` / ``snippet`` are a2kay-native
    owner-bridge helpers (no store). Every other command is a router verb,
    dispatched to the native verb CLI (:func:`a2kay.cli.verbs.main`).

    The verb CLI opens the sidecars eagerly; if another process on this vault already
    holds the owner lock, a read verb runs beside it and any other verb is refused
    (:class:`OwnerConflictError`) cleanly on stderr with a non-zero exit — never an
    opaque ``-32000`` traceback. (stdout is the MCP protocol channel; diagnostics go to stderr.)

    ``argv`` defaults to the process arguments; a test passes its own to run in-process.
    """
    argv = sys.argv[1:] if argv is None else list(argv)
    subcommand = _subcommand(argv)
    if subcommand == "serve":
        run_fastmcp_serve(argv)
        return
    if subcommand == "init":
        run_init(argv)
        return
    if subcommand == "migrate":
        # The one door to the migrations package; core imports it nowhere else (import-linter contract).
        from a2kay_migrations.cli import run as run_migrate  # noqa: PLC0415

        run_migrate(own_args(argv, "migrate"))
        return
    if subcommand == "admin" and _verb_after(argv, "admin") == "reid":
        run_admin_reid(argv)
        return
    native = {
        "bridge": run_bridge,
        "status": _run_status,
        "health": run_health,
        "models": run_models,
        "snippet": run_snippet,
        "owner-login-item": _run_owner_login_item,
        "owner-update": run_owner_update,
        "knowledge": run_knowledge,
        "vault-guard": run_vault_guard,
    }
    if subcommand in native:
        native[subcommand](argv)
        return
    if subcommand == "sync":
        # `a2kay sync` is `a2kay admin sync`: one sync now, through a running server if any.
        at = argv.index("sync")
        argv = [*argv[:at], "admin", "sync", *argv[at + 1 :]]
    if subcommand == "doctor":
        # `a2kay doctor` is `a2kay graph doctor`: lint every file with the write rules.
        at = argv.index("doctor")
        argv = [*argv[:at], "graph", "doctor", *argv[at + 1 :]]

    from a2kay.cli import fast  # noqa: PLC0415 — beside a running server this is all that loads

    handled = fast.run(argv)
    if handled is not None:
        raise SystemExit(handled)

    from a2kay.cli.verbs import main as run_verb_cli  # noqa: PLC0415 — deferred: build_components is heavy

    raise SystemExit(run_verb_cli(argv, own_commands=OWN_COMMANDS))


if __name__ == "__main__":
    main()
