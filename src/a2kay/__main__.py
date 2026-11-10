"""Console-script entrypoint for `a2kay`."""

from __future__ import annotations

import argparse
import subprocess
import sys
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import (
    GitError,
    NotAVaultError,
    OwnerConflictError,
    SearchAssetMissingError,
    StorageModeError,
    VaultFormatError,
)

if TYPE_CHECKING:
    from http.client import HTTPResponse
    from pathlib import Path

    from launchd_agent import Launchctl

ADMIN_REID_HELP = "Rename entity ids and rewrite every reference to them (offline: stop the server first)."

#: The commands a2kay runs before the verb parser, and what each does: their own ``--help``
#: says it first, and ``a2kay --help`` lists them all (a2kay-f971).
#: How long `a2kay status` waits for the server's MCP handshake. Unbounded, a server that accepts the
#: connection and never answers (held at a startup stage, wedged) hung status, and a test run, forever.
STATUS_PROBE_TIMEOUT_S = 10.0

OWN_COMMANDS: dict[str, str] = {
    "init": "Make the folder a vault.",
    "migrate": "Bring an older vault's a2kay files up to date with this version.",
    "serve": "Serve the vault to MCP clients.",
    "token": "Print the agent token a client sends to the shared server.",
    "bridge": "Relay MCP between stdio and the running server, for clients that only start programs.",
    "snippet": "Print the .mcp.json entry that attaches a client to the shared server.",
    "status": "Report whether the shared server is up, its version, and the vault history's state.",
    "health": "Print what the shared server waits for (its /healthz); exit 0 only when it is ready.",
    "models": "Pull the search models into the Hugging Face cache at their pinned revisions (`models pull`).",
    "knowledge": "Create or refresh the knowledge folder: Vault/, Import/, AGENTS.md, CLAUDE.md and .mcp.json (safe to repeat).",
    "vault-guard": "The hook that refuses a file tool aimed at the vault and names the MCP verb (reads a tool call on stdin).",
    "owner-login-item": "Install, remove, report, stop or start the macOS login item that keeps the server running.",
    "sync": "Same as `admin sync`: one history sync now, through a running server if any.",
    "doctor": "Same as `graph doctor`: lint every file with the write rules.",
    "admin reid": ADMIN_REID_HELP,
}

# The global flags that take a value, so `a2kay --vault X doctor` names `doctor`, not `X`.
_VALUE_FLAGS = frozenset({"--vault", "--config", "--instance"})


def _subcommand(argv: list[str]) -> str | None:
    """The CLI subcommand — the first token that is neither a flag nor a flag's value.

    ``serve`` / ``token`` / ``status`` / ``snippet`` are handled here natively (all but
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


def _own_args(argv: list[str], verb: str) -> list[str]:
    """``argv`` without its one ``verb`` token, wherever it sits (flags may come before it).

    Each owner verb parses the rest strictly (``parse_args``, ``--help`` kept): a flag it does
    not know is refused, never swallowed, since a swallowed ``--help`` runs the verb (a2kay-1k99).
    """
    at = argv.index(verb) if verb in argv else len(argv)
    return [*argv[:at], *argv[at + 1 :]]


def _run_fastmcp_serve(argv: list[str]) -> None:
    """Parse the ``serve`` flags and run a2kay's FastMCP server (blocking).

    The ``serve`` option surface (``--transport`` / ``--host`` / ``--port``); the
    internal spoke binds an ephemeral loopback port itself, so there is no
    socket-path flag. A flag it does not know is refused (exit 2, naming it), and ``--help``
    prints these options and starts nothing: a swallowed flag once turned ``serve --help``
    into a running server (a2kay-1k99). ``build_components`` (inside ``serve``)
    takes the owner lock eagerly, so an already-running session surfaces as
    :class:`OwnerConflictError` — refused cleanly on stderr, never an opaque
    ``-32000``.
    """
    parser = argparse.ArgumentParser(prog="a2kay serve", description=OWN_COMMANDS["serve"])
    parser.add_argument("--transport", default="stdio", choices=["stdio", "http"], help="stdio (one client) or http (the shared server)")
    parser.add_argument("--host", default="127.0.0.1", help="http: the address to bind")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="http: the port to bind")
    # --vault pins the vault explicitly (cwd-independent); the supervisor passes it
    # so a .app / uv-run cwd never decides which vault is served.
    parser.add_argument("--vault", default=None, help="the vault to serve (default: $A2KAY_VAULT, else the current folder)")
    # The CLI's global options (the verbs read them too): serve honours them instead of dropping them.
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(_own_args(argv, "serve"))
    from pathlib import Path  # noqa: PLC0415

    from a2kay.serve import serve  # noqa: PLC0415 — deferred: the server costs seconds to import, and only `serve` needs it
    from a2kay.transport.server_token import AuthModeError  # noqa: PLC0415 — deferred with `serve`

    vault_root = Path(args.vault) if args.vault else None
    config_root = Path(args.config) if args.config else None
    try:
        serve(args.instance, transport=args.transport, host=args.host, port=args.port, vault_root=vault_root, config_root=config_root)
    except (AuthModeError, NotAVaultError, OwnerConflictError, VaultFormatError, SearchAssetMissingError, GitError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _run_models(argv: list[str]) -> None:
    """Pull the embedder and the reranker into the Hugging Face cache, ahead of serving (ADR 0066).

    ``a2kay models pull`` fetches what is missing at the pinned revisions into ``HF_HOME`` (the
    models volume of a container), verifies each file and says so; a file already there is not
    fetched again. The HTTP server does the same at start when a file is missing; search itself
    never downloads. Exit 1, with the reason, when a file fails to fetch or to verify.
    """
    parser = argparse.ArgumentParser(prog="a2kay models", description=OWN_COMMANDS["models"])
    actions = parser.add_subparsers(dest="action", required=True, metavar="ACTION", help="what to do with the models")
    _ = actions.add_parser(
        "pull",
        help="fetch the missing model files at their pinned revisions, then verify them",
        description="Fetch the missing model files into the Hugging Face cache at their pinned revisions, then verify them.",
    )
    _ = parser.parse_args(_own_args(argv, "models"))
    import time  # noqa: PLC0415

    from a2kay.services.search.model_cache import ModelCache  # noqa: PLC0415 — only this command needs it
    from a2kay.transport.stage_log import PROGRESS_INTERVAL  # noqa: PLC0415

    last = {"at": 0.0, "done": -1}

    def progress(done: int, total: int) -> None:
        # A line at the server log's rate, and the last one: a 2 GB file must not print a line per chunk.
        if done != last["done"] and (done == total or time.monotonic() - last["at"] >= PROGRESS_INTERVAL):
            last["at"], last["done"] = time.monotonic(), done
            print(f"{done / 1_000_000:.1f} of {total / 1_000_000:.1f} MB")

    models = ModelCache.from_env()
    try:
        models.pull(progress=progress, say=print)
    except SearchAssetMissingError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"models: present at their pinned revisions in {models.cache}")


def _run_token(argv: list[str]) -> None:
    """Print this instance's agent token, minting it on first use (owner bridge §6).

    The token gates the shared server's agent surface. ``--header-json`` prints it as
    ``{"X-A2kay-Token": "<token>"}``, the shape Claude Code's ``headersHelper`` runs, so a
    client config names this command and never holds the token. Reads/writes only the
    0600 token file under the instance's derived root — never opens a store — so it is
    safe to run with a server already up, from any folder.
    """
    import argparse  # noqa: PLC0415
    import json  # noqa: PLC0415

    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay token", description=OWN_COMMANDS["token"])
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--header-json", action="store_true", help='print it as {"X-A2kay-Token": "<token>"}, for a headersHelper')
    args = parser.parse_args(_own_args(argv, "token"))
    token = resolve_server_token(VaultLayout.resolve(args.instance))
    print(json.dumps({SERVER_TOKEN_HEADER: token}) if args.header_json else token)


def _run_bridge(argv: list[str]) -> None:
    """Relay MCP between stdio and the running server, for clients that only start programs.

    Claude Desktop's Chat tab cannot reach an HTTP address; it starts ``a2kay bridge``. Starts
    the login item and waits when the server is down. Usage:
    ``a2kay bridge [--instance default] [--port 7842] [--wait 180]``.
    """
    import argparse  # noqa: PLC0415

    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.owner import bridge  # noqa: PLC0415
    from a2kay.transport.server_token import resolve_server_token  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay bridge", description=OWN_COMMANDS["bridge"])
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--wait", type=float, default=bridge.DEFAULT_WAIT, help="seconds to wait for a server that is down to come up")
    args = parser.parse_args(_own_args(argv, "bridge"))
    token = resolve_server_token(VaultLayout.resolve(args.instance))
    url = f"http://{args.host}:{args.port}/mcp/"
    try:
        bridge.run(url=url, token=token, instance=args.instance, wait=args.wait)
    except bridge.ServerUnreachableError as exc:
        print(f"a2kay bridge: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _run_snippet(argv: list[str]) -> None:
    """Print the `.mcp.json` entry a client pastes to attach to the shared server.

    The canonical attach recipe (url + port + the `X-A2kay-Token` header, token
    inlined and resolved), so a session attaches with no hand-editing. Reads/writes
    only the 0600 token file — never opens a store — so it is safe with a server up.
    Usage: ``a2kay snippet --port 7842``.
    """
    import argparse  # noqa: PLC0415

    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay snippet", description=OWN_COMMANDS["snippet"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    args = parser.parse_args(_own_args(argv, "snippet"))
    layout = VaultLayout.resolve(args.instance)
    print(mcp_json_snippet(instance=args.instance, host=args.host, port=args.port, layout=layout))


def _run_health(argv: list[str]) -> None:
    """Print the shared server's ``/healthz`` and exit 0 only when it is ready (ADR 0066).

    A container's healthcheck: the JSON names the readiness stage the server waits for and
    its progress, so ``docker inspect`` shows it. Unauthenticated, as ``/healthz`` is; it
    opens no store and reads no vault.
    """
    import argparse  # noqa: PLC0415
    import urllib.error  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay health", description=OWN_COMMANDS["health"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--timeout", type=float, default=5.0, help="seconds to wait for an answer")
    args = parser.parse_args(_own_args(argv, "health"))
    url = f"http://{args.host}:{args.port}/healthz"
    try:
        # No proxy: the server is the one this host's healthcheck means, never a proxy's.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        # `open` is typed loosely; for an http URL it is an HTTPResponse.
        with cast("HTTPResponse", opener.open(url, timeout=args.timeout)) as reply:
            body = reply.read().decode()
    except urllib.error.HTTPError as exc:
        # 503: the server answers but waits for a stage; the body says which.
        print(exc.read().decode())
        raise SystemExit(1) from exc
    except OSError as exc:
        print(f"a2kay: no server answers at {url} ({type(exc).__name__})", file=sys.stderr)
        raise SystemExit(1) from exc
    print(body)


def _search_coverage(host: str, port: int) -> str | None:
    """The one-line embedding coverage from the server's ``/healthz`` (ADR 0073), or None when it says none yet."""
    import json  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with cast("HTTPResponse", opener.open(f"http://{host}:{port}/healthz", timeout=5)) as reply:
            body = json.loads(reply.read().decode())
        c: dict[str, Any] = body["search"]["coverage"]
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
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.core.vault_format import VAULT_FORMAT, format_problem, read_format  # noqa: PLC0415
    from a2kay.transport.endpoint import connect  # noqa: PLC0415
    from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token  # noqa: PLC0415
    from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay status", description=OWN_COMMANDS["status"])
    parser.add_argument("--vault", type=Path, default=None, help="the vault to report on (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    args = parser.parse_args(_own_args(argv, "status"))
    url = f"http://{args.host}:{args.port}/mcp/"
    layout = VaultLayout.resolve("default", args.vault)
    token = resolve_server_token(layout)
    # The vault's format first: a server that refused the vault is not up, and this says why (ADR 0051).
    recorded = read_format(layout.vault_root)
    print(f"a2kay: vault format {recorded if recorded is not None else 'not recorded'}, this a2kay reads {VAULT_FORMAT}")
    problem = format_problem(recorded)
    if problem is not None:
        print(f"a2kay: {problem}", file=sys.stderr)

    async def _probe() -> str | None:
        client = connect(url, headers={SERVER_TOKEN_HEADER: token})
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
    from a2kay.services.history_sync import alert_text, read_status  # noqa: PLC0415

    history = read_status(layout.history_status_path)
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


def _run_init(argv: list[str]) -> None:
    """Make the folder a vault (the only command that creates one; init-only-vaults D1-D3, D7).

    Writes ``.a2kay/`` and the selected plugin, the ``.gitignore`` managed region and
    ``.gitattributes``; safe to run again. Runs no git command. Usage:
    ``a2kay init [--plugin kernel|none] [--vault PATH]``. An older vault is brought up to date by
    ``a2kay migrate``, not by init.
    """
    from pathlib import Path  # noqa: PLC0415

    import git_porcelain as git  # noqa: PLC0415

    from a2kay.app import init_vault  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay init", description=OWN_COMMANDS["init"])
    parser.add_argument("--plugin", action="append", default=None, help="plugin for a new vault: kernel (default) or none; repeatable")
    parser.add_argument(
        "--vault", type=Path, default=None, help="the folder to make a vault (default: $A2KAY_VAULT, else the current folder)"
    )
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(_own_args(argv, "init"))
    existed = VaultLayout.resolve(args.instance, args.vault, args.config).is_vault()
    try:
        layout = init_vault(
            args.instance,
            vault_root=args.vault,
            config_root=args.config,
            plugin=args.plugin,
        )
    except StorageModeError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"a2kay: {'updated' if existed else 'created'} the knowledge base at {layout.vault_root}")
    if not git.is_repo(layout.vault_root):
        print("a2kay: not a git repository yet — history needs one: run `git init` there")


def _run_admin_reid(argv: list[str]) -> None:
    """Rename entity ids in the vault and rewrite every reference to them (offline owner tool).

    ``a2kay admin reid OLD NEW`` or ``a2kay admin reid --map FILE`` (a JSON object of
    ``{"type/old": "type/new"}``). Stop the server first: this edits files directly, runs no
    version-control command, and takes the vault's owner lock. ``--dry-run`` prints the plan
    and writes nothing.
    """
    import json  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.core.owner_lock import OwnerLock  # noqa: PLC0415
    from a2kay.core.typed_errors import InvalidArgumentError  # noqa: PLC0415
    from a2kay.services.files.reid import apply_reid, plan_reid  # noqa: PLC0415
    from a2kay.services.ontology_store import OntologyStore  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay admin reid", description=ADMIN_REID_HELP)
    parser.add_argument("pair", nargs="*", help="OLD NEW: one rename, as type/id type/id")
    parser.add_argument("--map", type=Path, default=None, help='a JSON file of {"type/old": "type/new"} pairs, applied in one pass')
    parser.add_argument("--dry-run", action="store_true", help="print the plan (moves, rewrite counts per file); change nothing")
    parser.add_argument("--vault", type=Path, default=None, help="the vault (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--instance", default="default", help="the instance whose lock to take")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(_own_args(_own_args(argv, "admin"), "reid"))
    if len(args.pair) not in {0, 2} or (args.map is None) == (len(args.pair) == 0):
        parser.error("give one pair (OLD NEW) or --map FILE")
    pairs: dict[str, str] = {args.pair[0]: args.pair[1]} if args.pair else {}
    try:
        if args.map is not None:
            loaded: object = json.loads(Path(args.map).read_text(encoding="utf-8"))
            if not isinstance(loaded, dict) or not all(isinstance(v, str) for v in cast("dict[object, object]", loaded).values()):
                parser.error('--map must hold a JSON object of {"type/old": "type/new"}')
            pairs = {str(k): str(v) for k, v in cast("dict[object, object]", loaded).items()}
        layout = VaultLayout.resolve(args.instance, args.vault, args.config)
        if not layout.is_vault():
            msg = f"{layout.vault_root} is not an a2kay vault (run `a2kay init`)"
            raise NotAVaultError(msg)  # noqa: TRY301
        ontology = OntologyStore.for_layout(layout)
        ontology.load()
        lock = None if args.dry_run else OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root)
        try:
            plan = plan_reid(layout.vault_root, ontology.schemas, pairs)
            for line in plan.report():
                print(f"a2kay: {line}")
            if args.dry_run:
                print("a2kay: dry run: nothing was written")
            elif plan.changes_anything:
                apply_reid(layout.vault_root, plan, ontology.schemas)
                print("a2kay: done; run `a2kay admin reindex` before the server starts again")
            else:
                print("a2kay: nothing to rename")
        finally:
            if lock is not None:
                lock.release()
    except (InvalidArgumentError, NotAVaultError, OwnerConflictError, OSError, ValueError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _run_vault_guard(argv: list[str]) -> None:
    """The PreToolUse hook ``a2kay knowledge`` puts in the folder's settings. Usage: ``a2kay vault-guard VAULT``."""
    from pathlib import Path  # noqa: PLC0415

    from a2kay.owner.vault_guard import run  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay vault-guard", description=OWN_COMMANDS["vault-guard"])
    parser.add_argument("vault", type=Path, help="the vault folder whose files are refused")
    args = parser.parse_args(_own_args(argv, "vault-guard"))
    raise SystemExit(run(sys.stdin.read(), args.vault))


def _run_knowledge(argv: list[str]) -> None:
    """Create or refresh the knowledge folder (ADR 0046 §1). Usage: ``a2kay knowledge FOLDER``.

    ``--server URL --token T`` points the folder at a remote server and leaves ``Vault/`` out;
    ``--clone URL`` fills ``Vault/`` from the vault's repository, on a second machine.
    Opens no store, so it is safe with a server up.
    """
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.owner.knowledge_folder import KnowledgeFolderError, set_up  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay knowledge", description=OWN_COMMANDS["knowledge"])
    parser.add_argument("folder", type=Path, help="the knowledge folder, e.g. ~/Knowledge")
    parser.add_argument("--server", default=None, help="a remote server's MCP address; the folder then has no Vault/")
    parser.add_argument("--token", default=None, help="the remote server's token (with --server)")
    parser.add_argument("--clone", default=None, help="a git repository to clone into Vault/ when it is empty")
    parser.add_argument(
        "--user-settings",
        action="store_true",
        help="also add the vault's deny rules to ~/.claude/settings.json, so sessions opened outside the folder cannot read it either",
    )
    parser.add_argument("--host", default="127.0.0.1", help="the local server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the local server's port")
    parser.add_argument("--instance", default="default", help="the instance whose token and server name to use")
    args = parser.parse_args(_own_args(argv, "knowledge"))
    if args.server is not None and args.token is None:
        print("a2kay: --server needs --token: the server's token", file=sys.stderr)
        raise SystemExit(1)
    if args.server is not None and args.clone is not None:
        print("a2kay: --clone fills Vault/, which a remote server's folder does not have", file=sys.stderr)
        raise SystemExit(1)
    if args.server is None:
        from a2kay.transport.endpoint import MCP_PATH  # noqa: PLC0415
        from a2kay.transport.server_token import resolve_server_token  # noqa: PLC0415

        url = f"http://{args.host}:{args.port}{MCP_PATH}"
        token = resolve_server_token(VaultLayout.resolve(args.instance))
    else:
        url, token = args.server, args.token
    folder: Path = args.folder.expanduser()
    user_settings = Path.home() / ".claude" / "settings.json" if args.user_settings else None
    try:
        lines = set_up(
            folder,
            instance=args.instance,
            url=url,
            token=token,
            remote=args.server is not None,
            clone=args.clone,
            user_settings=user_settings,
        )
    except KnowledgeFolderError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"a2kay: knowledge folder {folder}")
    for line in lines:
        print(f"  {line}")
    if args.server is None and args.clone is None and not (folder / "Vault" / ".a2kay").exists():
        print(f"a2kay: Vault/ has no vault yet: run `a2kay init --vault {folder / 'Vault'}`")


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
        choices=["install", "uninstall", "status", "stop", "start"],
        help="install and load it, remove it, report it, or pause (stop) / resume (start) the supervised server",
    )
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--vault", default=None, help="vault to serve (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--inbox", default=None, help="folder the adopt-inbox sweep copies into the vault (off when absent)")
    args = parser.parse_args(_own_args(argv, "owner-login-item"))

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

    from a2kay.core.config_home import default_vault_root  # noqa: PLC0415
    from a2kay.owner import login_item as li  # noqa: PLC0415

    if args.action == "install":
        vault_root = Path(args.vault) if args.vault else default_vault_root()
        inbox_dir = Path(args.inbox).expanduser() if args.inbox else None
        path = li.install(instance=args.instance, vault_root=vault_root, agents_dir=agents_dir, run_launchctl=run, inbox_dir=inbox_dir)
        print(f"a2kay: login item installed and loaded → {path}")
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
    co-resident loopback-TCP spoke. ``token`` / ``status`` / ``snippet`` are a2kay-native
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
        _run_fastmcp_serve(argv)
        return
    if subcommand == "init":
        _run_init(argv)
        return
    if subcommand == "migrate":
        # The one door to the migrations package; core imports it nowhere else (import-linter contract).
        from a2kay_migrations.cli import run as run_migrate  # noqa: PLC0415

        run_migrate(_own_args(argv, "migrate"))
        return
    if subcommand == "admin" and _verb_after(argv, "admin") == "reid":
        _run_admin_reid(argv)
        return
    native = {
        "token": _run_token,
        "bridge": _run_bridge,
        "status": _run_status,
        "health": _run_health,
        "models": _run_models,
        "snippet": _run_snippet,
        "owner-login-item": _run_owner_login_item,
        "knowledge": _run_knowledge,
        "vault-guard": _run_vault_guard,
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
