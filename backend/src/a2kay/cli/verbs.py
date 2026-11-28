"""The native a2kay verb CLI — `a2kay <slug> <leaf> [--flags]`.

Every router verb is a two-level command (`a2kay entity read --type project
--id p1`); the flags come from the verb's own pydantic-`Field` signature, the bound
method is `asyncio.run`, and the result renders to stdout. A typed `AppError` maps
to its `kind` exit code (ADR 0004) with prose on stderr.

Design notes:
  * flags honor `Field(alias=)` — `--type`/`--id` (not the raw-param `--type-`);
  * the `schema` / `list-tools` introspection commands are dropped for v1;
  * output is compact JSON, a row list in it as one TSV string like an agent's MCP reply (page-tsv, a2kay-6cwt.16);
    `--json` keeps the row objects.

Verb enumeration goes through `verb_derivation.derive_cli_verbs`, and `AppError`
comes from the standalone `a2effect` package.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import inspect
import sys
from typing import TYPE_CHECKING, Any

from a2effect import AppError
from pydantic import BaseModel
from verb_cli import FlagJsonError, FlagSpec, flags_of, to_argparse

from a2kay.app import ROUTER_TYPES, build_components
from a2kay.cli import verb_table
from a2kay.cli.flags import describe_model_flags, forgive, kwargs_of
from a2kay.cli.render import exit_for, print_notices, print_server_result, render, render_error
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError, VaultFormatError
from a2kay.services.asks import open_count_line
from a2kay.verb_derivation import derive_cli_aliases, derive_cli_verbs

if TYPE_CHECKING:
    from collections.abc import Mapping


def _add_verb_flags(parser: argparse.ArgumentParser, fn: Any) -> list[FlagSpec]:
    """One flag per verb parameter (the shelf's ``verb-cli``); return the specs.

    ``dest`` is the Python parameter name (``type_``), so the bound method is called by its
    real signature; the ``Field(alias)`` only shapes the user-facing flag (``--type``).
    """
    specs = describe_model_flags(flags_of(fn))
    to_argparse(parser, specs)
    return specs


def _collect_kwargs(ns: argparse.Namespace, specs: list[FlagSpec]) -> dict[str, Any]:
    """Namespace → verb kwargs; a JSON flag that does not parse is a usage error (exit 2)."""
    try:
        return kwargs_of(ns, specs)
    except FlagJsonError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


def _payload(result: Any) -> Any:
    """A verb result as JSON data (pydantic model, list of models, or plain value)."""

    def dump(x: Any) -> Any:
        return x.model_dump(mode="json") if isinstance(x, BaseModel) else x

    if isinstance(result, BaseModel):
        return dump(result)
    if isinstance(result, (list, tuple)):
        return [dump(x) for x in result]
    return result


def _summary(doc: str) -> str:
    """A docstring's first sentence, for a one-line listing: docstrings wrap mid-sentence."""
    paragraph = " ".join(doc.split("\n\n", 1)[0].split())
    sentence, dot, _ = paragraph.partition(". ")
    return sentence + dot.strip()


def _build_parser(own_commands: Mapping[str, str] | None = None) -> tuple[argparse.ArgumentParser, dict[tuple[str, str], list[FlagSpec]]]:
    """Build the two-level `<slug> <leaf>` parser + a `(slug, leaf) → specs` map.

    From the router classes, so a command parses without opening the vault, whoever runs it.
    ``--help`` is how an agent finds its way (a2kay-f971): a router describes itself from its
    docstring, a verb prints its whole docstring (the text its MCP tool carries), and the top
    level lists ``own_commands``, the commands ``a2kay`` runs before this parser.
    """
    epilog = None
    if own_commands:
        width = max(map(len, own_commands))
        epilog = "commands:\n" + "\n".join(f"  {name:<{width}}  {text}" for name, text in own_commands.items())
    aliases = derive_cli_aliases(ROUTER_TYPES)
    named = ", ".join(f"{name} ({slug} {leaf})" for name, (slug, leaf) in sorted(aliases.items()))
    parser = argparse.ArgumentParser(
        prog="a2kay",
        description=f"a2kay knowledge-vault CLI. `a2kay <router> <verb> --help` explains a verb. MCP verb names work too: {named}.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    verb_table.add_global_options(parser)
    slug_sub = parser.add_subparsers(dest="_slug", required=True, metavar="<router>", title="routers")
    dispatch: dict[tuple[str, str], list[FlagSpec]] = {}
    for router in ROUTER_TYPES:
        about = inspect.getdoc(router) or ""
        router_parser = slug_sub.add_parser(router.slug, help=_summary(about), description=about)
        leaf_sub = router_parser.add_subparsers(dest="_leaf", required=True, metavar="<verb>", title="verbs")
        for leaf, fn in derive_cli_verbs(router):
            doc = inspect.getdoc(fn) or ""
            verb_parser = leaf_sub.add_parser(
                leaf, help=_summary(doc), description=doc, formatter_class=argparse.RawDescriptionHelpFormatter
            )
            dispatch[(router.slug, leaf)] = _add_verb_flags(verb_parser, fn)
    verb_table.write(dispatch, aliases)
    return parser, dispatch


def write_verb_table() -> None:
    """Make sure this build's verb table is written (the server does, before it opens its CLI
    endpoint, so the first CLI call beside it is already the fast one)."""
    _build_parser()


def _through_server(gopts: argparse.Namespace, verb: tuple[str, str], arguments: dict[str, Any]) -> int:
    """Run ``verb`` on the server that owns the vault and print what it returned."""
    from a2kay.cli import through_server  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.transport.version import ServerVersionSkewError  # noqa: PLC0415

    layout = VaultLayout.resolve(gopts.instance, gopts.vault, gopts.config)
    try:
        result = asyncio.run(through_server.call_server(layout, f"{verb[0]}_{verb[1]}", arguments, wait=through_server.WAIT_FOR_ENDPOINT))
    except (through_server.ServerStartingError, ServerVersionSkewError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    blocks = [getattr(block, "text", "") for block in result.content]
    text = blocks[0] if blocks else ""
    return print_server_result(
        verb, is_error=result.is_error, structured=result.structured_content, text=text, notices=blocks[1:], as_json=gopts.as_json
    )


def _spoke_for_run(components: Any) -> Any:
    """The internal spoke over ``components``, served for one job run by hand."""
    from a2kay.serve import serve_internal_spoke  # noqa: PLC0415 — the server stack loads only for a job run

    return serve_internal_spoke(components)


def _parse(rest: list[str], own_commands: Mapping[str, str] | None = None) -> tuple[tuple[str, str], dict[str, Any], list[FlagSpec]]:
    """``rest`` (a command without its global options) as the verb it runs, its keyword arguments and its flag specs."""
    parser, dispatch = _build_parser(own_commands)
    aliases = derive_cli_aliases(ROUTER_TYPES)
    if rest and (pair := aliases.get(rest[0])) is not None:
        rest = [*pair, *rest[1:]]  # `intro` writes routes as MCP calls: `find` is `graph query`
    elif len(rest) > 1 and (rest[0], rest[1]) not in dispatch and rest[0] in {r.slug for r in ROUTER_TYPES} and rest[1] in aliases:
        rest = [*aliases[rest[1]], *rest[2:]]  # `graph find`, `search find`: the MCP name under any router
    if len(rest) > 1 and (rest[0], rest[1]) in dispatch:
        rest = [*rest[:2], *forgive(rest[2:], dispatch[rest[0], rest[1]])]
    ns = parser.parse_args(rest)  # argparse exits 2 on unknown/missing
    # argparse dests, underscored so a verb's own `slug`/`leaf` parameter cannot
    # collide with them — not another object's private.
    verb = (ns._slug, ns._leaf)  # noqa: SLF001
    specs = dispatch[verb]
    return verb, _collect_kwargs(ns, specs), specs


def parse_verb(rest: list[str]) -> tuple[tuple[str, str], dict[str, Any]]:
    """The verb a command line runs and the arguments it passes, without opening any vault: what a route's
    terminal spelling is checked against (ADR 0068). A usage error exits 2, as it would at the terminal."""
    verb, kwargs, _specs = _parse(rest)
    return verb, kwargs


def main(argv: list[str] | None = None, *, own_commands: Mapping[str, str] | None = None) -> int:
    """Run one a2kay verb from the command line. See the module docstring for the grammar.

    Global `--vault`/`--config`/`--instance` are parsed first (they must precede the
    `<slug> <verb>`). The verb runs here, this process owning the vault for the one call; or,
    when a server owns it, on that server (cli-through-the-server). A typed error returns
    its `kind` exit code; argparse usage errors exit 2 (raised as `SystemExit`).
    ``own_commands`` (name → one line) are listed by the top-level ``--help``.
    """
    argv = sys.argv[1:] if argv is None else argv
    # A pre-parser for the global options only; the rest goes to the verbs' strict parse_args below.
    globals_parser = argparse.ArgumentParser(add_help=False)
    verb_table.add_global_options(globals_parser)
    gopts, rest = globals_parser.parse_known_args(argv)

    try:
        verb, kwargs, specs = _parse(rest, own_commands)
    except AppError as exc:
        return render_error(exc)  # an argument of the wrong shape, before any vault opens
    try:
        components = build_components(gopts.instance, vault_root=gopts.vault, config_root=gopts.config)
    except (NotAVaultError, VaultFormatError) as exc:
        # A vault in another format is refused too (ADR 0051). Only `a2kay init` makes a vault (init-only-vaults D2): refuse, write nothing.
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    except OwnerConflictError:
        return _through_server(gopts, verb, verb_table.wire_args(kwargs, specs))
    # A job run by hand reaches the stores this process holds through a spoke opened for
    # the run; it cannot open them beside the owner lock (a2kay-1tga).
    components.admin_router.job_spoke = functools.partial(_spoke_for_run, components)
    try:
        router = next(r for r in components.routers if r.slug == verb[0])
        try:
            result = asyncio.run(getattr(router, verb[1])(**kwargs))
        except AppError as exc:
            code = render_error(exc)
            print_notices(_open_asks_notice(components))
            return code
        notices = _open_asks_notice(components)
    finally:
        components.close()
    payload = _payload(result)
    print(render(payload, tsv=not gopts.as_json))
    print_notices(notices)
    return exit_for(verb, payload)


def _open_asks_notice(components: Any) -> list[str]:
    """The open-asks line an MCP result would carry, for the stderr of a verb run in this process."""
    line = open_count_line(components.graph)
    return [] if line is None else [line]


if __name__ == "__main__":
    raise SystemExit(main())
