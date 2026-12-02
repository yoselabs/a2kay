"""The CLI beside a running server: decide first, call, print (cli-fast-path).

A server that owns the vault writes ``cli.url`` once its CLI endpoint is bound. When that file
is there and this build's verb table (:mod:`a2kay.cli.verb_table`) knows the verb, the call goes
straight to the endpoint with the shelf's light client, and the app, the routers and the MCP
stack are never imported. Anything this path cannot settle returns ``None`` and the full CLI
runs as it always did: no ``cli.url``, no table, ``--help``, a verb it does not know, an
endpoint that refuses the connection (a ``cli.url`` left by a server that stopped).
"""

from __future__ import annotations

import argparse
import sys

from mcp_call import EndpointRefused, McpCallError, McpEndpoint
from verb_cli import FlagJsonError, FlagSpec, to_argparse
from verb_cli.lenient import lenient_kwargs_of, rewrite

from a2kay.cli import verb_table
from a2kay.cli.flags import LENIENT
from a2kay.cli.render import print_server_result
from a2kay.core.layout import VaultLayout
from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version

#: How long one verb may run on the server, in seconds: a cold reindex of a large vault takes minutes.
CALL_TIMEOUT_SECONDS = 30 * 60.0
_HELP = frozenset({"-h", "--help"})


def run(argv: list[str]) -> int | None:
    """Run ``argv`` through the server that owns the vault; ``None`` when the full CLI must."""
    plan = _plan(argv)
    if plan is None:
        return None
    _layout, url, slug, leaf, flags, specs, as_json = plan
    parser = argparse.ArgumentParser(prog=f"a2kay {slug} {leaf}")
    to_argparse(parser, specs)
    ns = parser.parse_args(rewrite(flags, specs, LENIENT))  # argparse exits 2 on unknown/missing, as the full parser does
    try:
        arguments = verb_table.wire_args(lenient_kwargs_of(ns, specs), specs)
    except FlagJsonError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        return 2
    try:
        with McpEndpoint(url, timeout=CALL_TIMEOUT_SECONDS) as server:
            check_attach_version(build_identity(), server.server.version)
            result = server.call(f"{slug}_{leaf}", arguments)
    except EndpointRefused:
        return None
    except (ServerVersionSkewError, McpCallError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    blocks = [str(block.get("text", "")) for block in result.content if block.get("type") == "text"]
    return print_server_result(
        (slug, leaf),
        is_error=result.is_error,
        structured=result.structured,
        text=blocks[0] if blocks else "",
        notices=blocks[1:],
        as_json=as_json,
    )


def _plan(argv: list[str]) -> tuple[VaultLayout, str, str, str, list[str], list[FlagSpec], bool] | None:
    """What to call and with which flags, or ``None`` when this path cannot settle the command."""
    if _HELP.intersection(argv):
        return None
    globals_parser = argparse.ArgumentParser(add_help=False)
    verb_table.add_global_options(globals_parser)
    gopts, rest = globals_parser.parse_known_args(argv)
    if rest and not rest[0].startswith("-") and (pair := verb_table.alias_of(rest[0])) is not None:
        rest = [*pair, *rest[1:]]  # an MCP verb name: `find` is `graph query`
    if len(rest) < 2 or rest[0].startswith("-") or rest[1].startswith("-"):
        return None
    slug, leaf, *flags = rest
    layout = VaultLayout.resolve(gopts.instance, gopts.vault, gopts.config)
    url = _endpoint_url(layout)
    specs = verb_table.specs_for(slug, leaf) if url else None
    if url is not None and specs is None and (pair := verb_table.alias_of(leaf)) is not None:
        slug, leaf = pair  # `graph find`, `search find`: the MCP name under any router
        specs = verb_table.specs_for(slug, leaf)
    if url is None or specs is None:
        return None
    return layout, url, slug, leaf, flags, specs, gopts.as_json


def _endpoint_url(layout: VaultLayout) -> str | None:
    try:
        return layout.cli_url_path.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


__all__ = ["CALL_TIMEOUT_SECONDS", "run"]
