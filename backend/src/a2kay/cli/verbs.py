"""The native a2kay verb CLI — `a2kay <slug> <leaf> [--flags]`.

The tree, the flags, `--help`, the forgiving spellings and the print are the shelf's (`verbs.App.cli`), built from the router
classes so a command parses without opening the vault. What is a2kay's own stays here as the hooks: opening the vault for the
one call (or, when a server owns it, calling the server), the TSV render, the exit codes (ADR 0004) and the notices on stderr.

  * the global options (`--vault`, `--config`, `--instance`, `--json`) are the shared flags of every verb;
  * output is compact JSON, a row list in it as one TSV string like an agent's MCP reply (page-tsv, a2kay-6cwt.16);
    `--json` keeps the row objects.
"""

from __future__ import annotations

import asyncio
import functools
import json
import sys
from dataclasses import dataclass
from pathlib import Path  # noqa: TC003 — the shared options' annotation is read at run time
from typing import TYPE_CHECKING, Annotated

import verbs
from a2effect import AppError
from pydantic import BaseModel, Field
from verb_cli import choice_flags_of

from a2kay.app import ROUTER_TYPES, build_components
from a2kay.cli import verb_table
from a2kay.cli.flags import LENIENT, refuse_non_object
from a2kay.cli.render import BUG_EXIT, KIND_EXIT, error_text, exit_for, print_notices, render
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError, VaultFormatError
from a2kay.services.asks import open_count_line

if TYPE_CHECKING:
    from collections.abc import Mapping
    from contextlib import AbstractAsyncContextManager

    from verb_cli import FlagSpec

    # `verbs` exports `CliHooks` but not the `Cli` that `App.cli` returns; the shelf follow-up is to export it.
    from verbs._cli import Cli

    from a2kay.app import Components


@dataclass(frozen=True)
class GlobalOptions:
    """The options every verb takes; they go before or after ``<router> <verb>``."""

    vault: Annotated[Path | None, Field(description="the vault to use (default: $A2KAY_VAULT, else the current folder)")] = None
    config: Annotated[Path | None, Field(description="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")] = None
    instance: Annotated[str, Field(description="the instance whose derived data and lock to use")] = "default"
    json: Annotated[bool, Field(description="print row lists as JSON objects (the default is TSV, as an agent's MCP reply)")] = False

    @property
    def as_json(self) -> bool:
        return self.json


def _cli_app() -> verbs.App:
    """The routers' verbs declared by class: signatures for the parser, no vault, nothing to run."""
    app = verbs.App("a2kay", version="0")
    for router in ROUTER_TYPES:
        app.include(router, group=router.slug)
    return app


def _split(name: str) -> tuple[str, str]:
    """``entity_read`` as ``("entity", "read")``: a registry name is ``<router slug>_<verb>``."""
    slug, _, leaf = name.partition("_")
    return slug, leaf


def _shortcuts(app: verbs.App) -> dict[str, tuple[str, str]]:
    """``mcp name -> (router slug, leaf)`` for every verb an agent reaches over MCP.

    The CLI takes an agent's MCP spelling as a top-level command (``a2kay find`` is ``a2kay graph query``), because ``intro``
    writes its routes in that spelling (a2kay-6x01.19). A name that is also a router slug stays the router.
    """
    from a2kay.mcp.server import agent_name  # noqa: PLC0415 — the server stack loads only to name the verbs

    slugs = {r.slug for r in ROUTER_TYPES}
    out: dict[str, tuple[str, str]] = {}
    for tool in app.build_tools(surface="mcp"):
        spelling = agent_name(tool)
        if spelling not in slugs:
            out.setdefault(spelling, _split(tool.name))
    return out


def _payload(result: object) -> object:
    """A verb result as JSON data (pydantic model, list of models, or plain value)."""

    def dump(x: object) -> object:
        return x.model_dump(mode="json") if isinstance(x, BaseModel) else x

    if isinstance(result, BaseModel):
        return dump(result)
    if isinstance(result, (list, tuple)):
        return [dump(x) for x in result]
    return result


def _open_asks_notice(components: Components) -> list[str]:
    """The open-asks line an MCP result would carry, for the stderr of a verb run in this process."""
    line = open_count_line(components.graph)
    return [] if line is None else [line]


def _spoke_for_run(components: Components) -> AbstractAsyncContextManager[str]:
    """The internal spoke over ``components``, served for one job run by hand."""
    from a2kay.serve import serve_internal_spoke  # noqa: PLC0415 — the server stack loads only for a job run

    return serve_internal_spoke(components)


async def _through_server(opts: GlobalOptions, name: str, arguments: dict[str, object]) -> object:
    """Run ``name`` on the server that owns the vault; its value comes back, its notices go to stderr, its refusal is raised."""
    from a2kay.cli import through_server  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.core.typed_errors import error_for  # noqa: PLC0415 — the error catalogue, only when one came back
    from a2kay.transport.version import ServerVersionSkewError  # noqa: PLC0415

    layout = VaultLayout.resolve(opts.instance, opts.vault, opts.config)
    try:
        result = await through_server.call_server(layout, name, arguments, wait=through_server.WAIT_FOR_ENDPOINT)
    except (through_server.ServerStartingError, ServerVersionSkewError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    blocks = [getattr(block, "text", "") for block in result.content]
    text = blocks[0] if blocks else ""
    print_notices(blocks[1:])
    if result.is_error:
        raw_envelope = (result.structured_content or {}).get("error")
        envelope: dict[str, object] = raw_envelope if isinstance(raw_envelope, dict) else {}
        exc = error_for(envelope)
        if exc is not None:
            raise exc
        print(f"a2kay: {envelope.get('message') or text or 'the server reported an error'}", file=sys.stderr)
        raise SystemExit(BUG_EXIT)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class _Runner:
    """The hooks of one CLI: what runs a verb, prints its value, and says how it exits.

    `cli` is set by `_build` right after the hooks are bound: the hooks are the runner's methods, so the runner exists first.
    """

    cli: Cli

    def specs(self, name: str) -> list[FlagSpec]:
        slug, leaf = _split(name)
        specs: list[FlagSpec] = self.cli.groups[slug].specs(leaf)
        return specs

    def checked(self, name: str, kwargs: dict[str, object]) -> None:
        """The refusals a2kay makes before any vault opens: an object-typed argument that is not an object."""
        refuse_non_object(self.specs(name), kwargs)

    async def call(self, name: str, kwargs: dict[str, object]) -> object:
        """Run one verb: in this process, which owns the vault for the one call; or on the server that owns it."""
        opts: GlobalOptions = verbs.shared()
        self.checked(name, kwargs)
        try:
            components = build_components(opts.instance, vault_root=opts.vault, config_root=opts.config)
        except (NotAVaultError, VaultFormatError) as exc:
            # A vault in another format is refused too (ADR 0051). Only `a2kay init` makes a vault (init-only-vaults D2).
            print(f"a2kay: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        except OwnerConflictError:
            return await _through_server(opts, name, verb_table.wire_args(kwargs, self.specs(name)))
        # A job run by hand reaches the stores this process holds through a spoke opened for
        # the run; it cannot open them beside the owner lock (a2kay-1tga).
        components.admin_router.job_spoke = functools.partial(_spoke_for_run, components)
        slug, leaf = _split(name)
        try:
            router = next(r for r in components.routers if r.slug == slug)
            try:
                result = await getattr(router, leaf)(**kwargs)
            except AppError:
                print_notices(_open_asks_notice(components))
                raise
            notices = _open_asks_notice(components)
        finally:
            components.close()
        print_notices(notices)
        return result

    def render(self, _name: str, value: object) -> str:
        opts: GlobalOptions = verbs.shared()
        return render(_payload(value), tsv=not opts.as_json)

    def exit_for(self, name: str, value: object) -> int:
        return exit_for(_split(name), _payload(value))

    def render_error(self, exc: Exception) -> str | None:
        return error_text(exc) if isinstance(exc, AppError) else None


def _listing(title: str, rows: Mapping[str, str]) -> str:
    width = max(map(len, rows))
    return f"{title}:\n" + "\n".join(f"  {name:<{width}}  {text}" for name, text in rows.items())


async def _build(own_commands: Mapping[str, str] | None = None) -> tuple[Cli, _Runner]:
    app = _cli_app()
    shortcuts = _shortcuts(app)
    named = ", ".join(f"{name} ({slug} {leaf})" for name, (slug, leaf) in sorted(shortcuts.items()))
    options = {spec.flag: spec.help or "" for spec in choice_flags_of(GlobalOptions)}
    sections = [_listing("global options (before or after the command)", options)]
    if own_commands:
        sections.append(_listing("commands", own_commands))
    epilog = "\n\n".join(sections)
    runner = _Runner()
    runner.cli = await app.cli(
        shared=GlobalOptions,
        description=f"a2kay knowledge-vault CLI. `a2kay <router> <verb> --help` explains a verb. MCP verb names work too: {named}.",
        epilog=epilog,
        shortcuts=shortcuts,
        lenient=LENIENT,
        hooks=verbs.CliHooks(
            call=runner.call,
            render=runner.render,
            exit_for=runner.exit_for,
            render_error=runner.render_error,
            exit_codes={kind: code for kind, code in KIND_EXIT.items() if code is not None},
            defect_exit=BUG_EXIT,
        ),
    )
    return runner.cli, runner


async def table() -> tuple[dict[tuple[str, str], list[FlagSpec]], dict[str, tuple[str, str]]]:
    """Every verb's flags, and the MCP spellings the CLI takes, as the fast path beside a server reads them."""
    app = _cli_app()
    shortcuts = _shortcuts(app)
    cli = await app.cli(shared=GlobalOptions, shortcuts=shortcuts)
    return {(slug, leaf): group.specs(leaf) for slug, group in cli.groups.items() for leaf in group.verbs}, shortcuts


async def write_verb_table() -> None:
    """Make sure this build's verb table is written (the server does, before it opens its CLI
    endpoint, so the first CLI call beside it is already the fast one)."""
    verb_table.write(*await table())


def parse_verb(rest: list[str]) -> tuple[tuple[str, str], dict[str, object]]:
    """The verb a command line runs and the arguments it passes, without opening any vault: what a route's
    terminal spelling is checked against (ADR 0068). A usage error exits 2, as it would at the terminal."""
    cli, runner = asyncio.run(_build())
    name, kwargs = cli.resolve(rest, prog="a2kay")
    kwargs.pop("shared", None)
    runner.checked(name, kwargs)
    return _split(name), kwargs


def main(argv: list[str] | None = None, *, own_commands: Mapping[str, str] | None = None) -> int:
    """Run one a2kay verb from the command line. See the module docstring for the grammar.

    The verb runs here, this process owning the vault for the one call; or, when a server owns it, on that server
    (cli-through-the-server). A typed error returns its `kind` exit code; usage errors exit 2.
    ``own_commands`` (name → one line) are listed by the top-level ``--help``.
    """
    argv = sys.argv[1:] if argv is None else argv

    async def go() -> int:
        cli, _runner = await _build(own_commands)
        code: int = await cli.run(argv, prog="a2kay")
        return code

    try:
        return asyncio.run(go())
    except SystemExit as exc:  # a refusal that printed its own message
        return exc.code if isinstance(exc.code, int) else 1


if __name__ == "__main__":
    raise SystemExit(main())
