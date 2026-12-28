from __future__ import annotations

import asyncio
import functools
import json
import sys
from typing import TYPE_CHECKING

import verbs
from a2effect import AppError
from pydantic import BaseModel
from verb_cli import choice_flags_of

from a2kay.app import build_components
from a2kay.cli.flags import LENIENT, refuse_non_object
from a2kay.cli.render import BUG_EXIT, KIND_EXIT, error_text, exit_for, print_notices, render
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError, VaultFormatError
from a2kay.services.asks import open_count_line
from a2kay.verb_surface import table as verb_table
from a2kay.verb_surface.grammar import GlobalOptions, cli_app, shortcuts_of, split_name

if TYPE_CHECKING:
    from collections.abc import Mapping
    from contextlib import AbstractAsyncContextManager

    from verb_cli import FlagSpec
    from verbs._cli import Cli

    from a2kay.app import Components


def _payload(result: object) -> object:

    def dump(x: object) -> object:
        return x.model_dump(mode="json") if isinstance(x, BaseModel) else x

    if isinstance(result, BaseModel):
        return dump(result)
    if isinstance(result, (list, tuple)):
        return [dump(x) for x in result]
    return result


def _open_asks_notice(components: Components) -> list[str]:
    line = open_count_line(components.graph)
    return [] if line is None else [line]


def _spoke_for_run(components: Components) -> AbstractAsyncContextManager[str]:
    from a2kay.mcp.loopback import serve_internal_spoke  # noqa: PLC0415

    return serve_internal_spoke(components)


async def _through_server(opts: GlobalOptions, name: str, arguments: dict[str, object]) -> object:
    from a2kay.core.typed_errors import error_for  # noqa: PLC0415
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from a2kay.transport import cli_endpoint  # noqa: PLC0415
    from a2kay.transport.version import ServerVersionSkewError  # noqa: PLC0415

    layout = VaultLayout.resolve(opts.instance, opts.vault, opts.config)
    try:
        result = await cli_endpoint.call_server(layout, name, arguments, wait=cli_endpoint.WAIT_FOR_ENDPOINT)
    except (cli_endpoint.ServerStartingError, ServerVersionSkewError) as exc:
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
    cli: Cli

    def specs(self, name: str) -> list[FlagSpec]:
        slug, leaf = split_name(name)
        specs: list[FlagSpec] = self.cli.groups[slug].specs(leaf)
        return specs

    def checked(self, name: str, kwargs: dict[str, object]) -> None:
        refuse_non_object(self.specs(name), kwargs)

    async def call(self, name: str, kwargs: dict[str, object]) -> object:
        opts: GlobalOptions = verbs.shared()
        self.checked(name, kwargs)
        try:
            components = build_components(opts.instance, vault_root=opts.vault, config_root=opts.config)
        except (NotAVaultError, VaultFormatError) as exc:
            print(f"a2kay: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        except OwnerConflictError:
            return await _through_server(opts, name, verb_table.wire_args(kwargs, self.specs(name)))
        components.admin_router.job_spoke = functools.partial(_spoke_for_run, components)
        slug, leaf = split_name(name)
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
        return exit_for(split_name(name), _payload(value))

    def render_error(self, exc: Exception) -> str | None:
        return error_text(exc) if isinstance(exc, AppError) else None


def _listing(title: str, rows: Mapping[str, str]) -> str:
    width = max(map(len, rows))
    return f"{title}:\n" + "\n".join(f"  {name:<{width}}  {text}" for name, text in rows.items())


async def _build(own_commands: Mapping[str, str] | None = None) -> tuple[Cli, _Runner]:
    app = cli_app()
    shortcuts = shortcuts_of(app)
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


def parse_verb(rest: list[str]) -> tuple[tuple[str, str], dict[str, object]]:
    cli, runner = asyncio.run(_build())
    name, kwargs = cli.resolve(rest, prog="a2kay")
    kwargs.pop("shared", None)
    runner.checked(name, kwargs)
    return split_name(name), kwargs


def main(argv: list[str] | None = None, *, own_commands: Mapping[str, str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv

    async def go() -> int:
        cli, _runner = await _build(own_commands)
        code: int = await cli.run(argv, prog="a2kay")
        return code

    try:
        return asyncio.run(go())
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1


if __name__ == "__main__":
    raise SystemExit(main())
