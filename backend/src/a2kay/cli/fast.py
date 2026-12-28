from __future__ import annotations

import argparse
import sys

from mcp_call import EndpointRefused, McpCallError, McpEndpoint
from verb_cli import FlagJsonError, FlagSpec, to_argparse
from verb_cli.lenient import lenient_kwargs_of, rewrite

from a2kay.cli.flags import LENIENT
from a2kay.cli.render import print_server_result
from a2kay.core.ports import CALL_TIMEOUT_SECONDS
from a2kay.core.vault.layout import VaultLayout
from a2kay.transport.version import ServerVersionSkewError, build_identity, check_attach_version
from a2kay.verb_surface import table as verb_table

_HELP = frozenset({"-h", "--help"})


def run(argv: list[str]) -> int | None:
    plan = _plan(argv)
    if plan is None:
        return None
    _layout, url, slug, leaf, flags, specs, as_json = plan
    parser = argparse.ArgumentParser(prog=f"a2kay {slug} {leaf}")
    to_argparse(parser, specs)
    ns = parser.parse_args(rewrite(flags, specs, LENIENT))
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
    if _HELP.intersection(argv):
        return None
    globals_parser = argparse.ArgumentParser(add_help=False)
    verb_table.add_global_options(globals_parser)
    gopts, rest = globals_parser.parse_known_args(argv)
    if rest and not rest[0].startswith("-") and (pair := verb_table.alias_of(rest[0])) is not None:
        rest = [*pair, *rest[1:]]
    if len(rest) < 2 or rest[0].startswith("-") or rest[1].startswith("-"):
        return None
    slug, leaf, *flags = rest
    layout = VaultLayout.resolve(gopts.instance, gopts.vault, gopts.config)
    url = _endpoint_url(layout)
    specs = verb_table.specs_for(slug, leaf) if url else None
    if url is not None and specs is None and (pair := verb_table.alias_of(leaf)) is not None:
        slug, leaf = pair
        specs = verb_table.specs_for(slug, leaf)
    if url is None or specs is None:
        return None
    return layout, url, slug, leaf, flags, specs, gopts.as_json


def _endpoint_url(layout: VaultLayout) -> str | None:
    try:
        return layout.cli_url_path.read_text(encoding="utf-8").strip() or None
    except FileNotFoundError:
        return None


__all__ = ["run"]
