from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING, cast

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import (
    GitError,
    NotAVaultError,
    OwnerConflictError,
    SearchAssetMissingError,
    VaultFormatError,
)

if TYPE_CHECKING:
    from http.client import HTTPResponse

from a2kay.cli.commands import OWN_COMMANDS, own_args


def run_fastmcp_serve(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="a2kay serve", description=OWN_COMMANDS["serve"])
    parser.add_argument("--transport", default="stdio", choices=["stdio", "http"], help="stdio (one client) or http (the shared server)")
    parser.add_argument("--host", default="127.0.0.1", help="http: the address to bind")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="http: the port to bind")
    parser.add_argument("--vault", default=None, help="the vault to serve (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--log-file", default=None, help="http: also write the log here, rolled daily, 30 days kept")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(own_args(argv, "serve"))
    from pathlib import Path  # noqa: PLC0415

    from a2kay.serve import serve  # noqa: PLC0415

    vault_root = Path(args.vault) if args.vault else None
    config_root = Path(args.config) if args.config else None
    log_file = Path(args.log_file) if args.log_file else None
    try:
        serve(
            args.instance,
            transport=args.transport,
            host=args.host,
            port=args.port,
            vault_root=vault_root,
            config_root=config_root,
            log_file=log_file,
        )
    except (NotAVaultError, OwnerConflictError, VaultFormatError, SearchAssetMissingError, GitError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def run_models(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="a2kay models", description=OWN_COMMANDS["models"])
    actions = parser.add_subparsers(dest="action", required=True, metavar="ACTION", help="what to do with the models")
    _ = actions.add_parser(
        "pull",
        help="fetch the missing model files at their pinned revisions, then verify them",
        description="Fetch the missing model files into the Hugging Face cache at their pinned revisions, then verify them.",
    )
    _ = parser.parse_args(own_args(argv, "models"))
    import time  # noqa: PLC0415

    from a2kay.services.search.model_cache import ModelCache  # noqa: PLC0415
    from a2kay.transport.stage_log import PROGRESS_INTERVAL  # noqa: PLC0415

    last = {"at": 0.0, "done": -1}

    def progress(done: int, total: int) -> None:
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


def run_bridge(argv: list[str]) -> None:
    import argparse  # noqa: PLC0415

    from a2kay.owner import bridge  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay bridge", description=OWN_COMMANDS["bridge"])
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--wait", type=float, default=bridge.DEFAULT_WAIT, help="seconds to wait for a server that is down to come up")
    args = parser.parse_args(own_args(argv, "bridge"))
    url = f"http://{args.host}:{args.port}/mcp/"
    try:
        bridge.run(url=url, instance=args.instance, wait=args.wait)
    except bridge.ServerUnreachableError as exc:
        print(f"a2kay bridge: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def run_snippet(argv: list[str]) -> None:
    import argparse  # noqa: PLC0415

    from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay snippet", description=OWN_COMMANDS["snippet"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    args = parser.parse_args(own_args(argv, "snippet"))
    print(mcp_json_snippet(instance=args.instance, host=args.host, port=args.port))


def run_health(argv: list[str]) -> None:
    import argparse  # noqa: PLC0415
    import urllib.error  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay health", description=OWN_COMMANDS["health"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--timeout", type=float, default=5.0, help="seconds to wait for an answer")
    args = parser.parse_args(own_args(argv, "health"))
    url = f"http://{args.host}:{args.port}/healthz"
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with cast("HTTPResponse", opener.open(url, timeout=args.timeout)) as reply:
            body = reply.read().decode()
    except urllib.error.HTTPError as exc:
        print(exc.read().decode())
        raise SystemExit(1) from exc
    except OSError as exc:
        print(f"a2kay: no server answers at {url} ({type(exc).__name__})", file=sys.stderr)
        raise SystemExit(1) from exc
    print(body)
