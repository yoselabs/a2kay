"""The native a2kay verb CLI — `a2kay <slug> <leaf> [--flags]`.

Every router verb is a two-level command (`a2kay entity read --type project
--id p1`); the flags come from the verb's own pydantic-`Field` signature, the bound
method is `asyncio.run`, and the result renders to stdout. A typed `AppError` maps
to its `kind` exit code (ADR 0004) with prose on stderr.

Design notes:
  * flags honor `Field(alias=)` — `--type`/`--id` (not the raw-param `--type-`);
  * the `schema` / `list-tools` introspection commands are dropped for v1;
  * output is native compact JSON. Token-lean `page-tsv`/TSV type-routing is a
    later enhancement; `--json` already pins JSON for forward compatibility.

Verb enumeration goes through `verb_derivation.derive_cli_verbs`, and `AppError`
comes from the standalone `a2effect` package.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import inspect
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2effect import AppError
from a2effect.errors import AuthError, InfrastructureError, InputError, PolicyError
from pydantic import BaseModel
from verb_cli import FlagJsonError, FlagSpec, flags_of, kwargs_of, to_argparse

from a2kay.app import ROUTER_TYPES, build_components
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError
from a2kay.verb_derivation import derive_cli_verbs

if TYPE_CHECKING:
    from collections.abc import Mapping

# kind → CLI exit code (ADR 0004), read off a2effect's kind bases, which a2kay's errors
# do not subclass. `input` collides with argparse's own usage-error code 2 by design (both
# are "bad input"). `bug` has no base there: it exits EX_SOFTWARE.
_KIND_EXIT = {base.kind: base.cli_exit_code for base in (InputError, AuthError, PolicyError, InfrastructureError)}
_BUG_EXIT = 70
_KIND_LABEL = {
    "input": "Input error",
    "auth": "Authentication required",
    "policy": "Not allowed",
    "infra": "Service unavailable",
    "bug": "Internal error",
}


def _add_verb_flags(parser: argparse.ArgumentParser, fn: Any) -> list[FlagSpec]:
    """One flag per verb parameter (the shelf's ``verb-cli``); return the specs.

    ``dest`` is the Python parameter name (``type_``), so the bound method is called by its
    real signature; the ``Field(alias)`` only shapes the user-facing flag (``--type``).
    """
    specs = flags_of(fn)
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


def _render(payload: Any) -> str:
    """Compact JSON of a verb result."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, default=str)


def _render_error(exc: AppError) -> int:
    """Print a typed error to stderr — its code, message and hint, as the envelope names
    them — and return its `kind` exit code (ADR 0004)."""
    kind = getattr(exc, "base_kind", None) or getattr(exc, "kind", "bug")
    label = _KIND_LABEL.get(kind, "Error")
    envelope = exc.to_envelope_dict()
    print(f"{label} ({envelope['code']}): {envelope['message']}", file=sys.stderr)
    if envelope["hint"]:
        print(f"\nHint: {envelope['hint']}", file=sys.stderr)
    code = getattr(type(exc), "cli_exit_code", None)
    if code is None:
        code = _KIND_EXIT.get(kind)
    return _BUG_EXIT if code is None else code


def _summary(doc: str) -> str:
    """A docstring's first sentence, for a one-line listing: docstrings wrap mid-sentence."""
    paragraph = " ".join(doc.split("\n\n", 1)[0].split())
    sentence, dot, _ = paragraph.partition(". ")
    return sentence + dot.strip()


def _add_global_options(parser: argparse.ArgumentParser) -> None:
    """The options every verb takes; they go before ``<router> <verb>``."""
    parser.add_argument("--vault", type=Path, default=None, help="the vault to use (default: the current folder)")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--json", dest="_json", action="store_true", help="print the result as JSON (the default today)")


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
    parser = argparse.ArgumentParser(
        prog="a2kay",
        description="a2kay knowledge-vault CLI. `a2kay <router> <verb> --help` explains a verb.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    _add_global_options(parser)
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
    return parser, dispatch


def _exit_for(verb: tuple[str, str], payload: Any) -> int:
    """Non-zero when an owner command found something to fix, so scripts can act on it."""
    found: dict[str, Any] = payload if isinstance(payload, dict) else {}
    if verb == ("admin", "sync"):
        return 1 if found.get("state") in _SYNC_NEEDS_OWNER else 0
    if verb == ("admin", "verify_attachments"):
        return 1 if found.get("problems") else 0
    if verb == ("graph", "doctor"):
        failing = [f for f in found.get("schema_findings") or () if f.get("severity") in {"warn", "block"}]
        return 1 if failing or found.get("broken_refs") else 0
    return 0


_SYNC_NEEDS_OWNER = frozenset({"conflict", "blocked", "auth"})


def _wire_args(kwargs: dict[str, Any], specs: list[FlagSpec]) -> dict[str, Any]:
    """Verb kwargs as the CLI endpoint's tool takes them: by wire name, as JSON data.

    The wire name is the one the flag was made from (the `Field` alias, `type` for `type_`):
    no a2kay alias carries a `-`, so the flag reads back to it.
    """
    wire = {spec.dest: spec.flag.removeprefix("--").replace("-", "_") for spec in specs}
    return {wire[k]: _json_value(v) for k, v in kwargs.items()}


def _json_value(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True)
    return str(value) if isinstance(value, Path) else value


def _through_server(gopts: argparse.Namespace, verb: tuple[str, str], arguments: dict[str, Any]) -> int:
    """Run ``verb`` on the server that owns the vault and print what it returned."""
    from a2kay.cli import through_server  # noqa: PLC0415
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.services.jobs.spoke_client import rehydrate  # noqa: PLC0415
    from a2kay.transport.version import ServerVersionSkewError  # noqa: PLC0415

    layout = VaultLayout.resolve(gopts.instance, gopts.vault or Path.cwd(), gopts.config)
    try:
        result = asyncio.run(through_server.call_server(layout, f"{verb[0]}_{verb[1]}", arguments, wait=through_server.WAIT_FOR_ENDPOINT))
    except (through_server.ServerStartingError, ServerVersionSkewError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    if result.is_error:
        envelope = (result.structured_content or {}).get("error") or {}
        exc = rehydrate(envelope)
        if isinstance(exc, AppError):
            return _render_error(exc)
        print(f"a2kay: {exc}", file=sys.stderr)
        return _BUG_EXIT
    text = "".join(getattr(block, "text", "") for block in result.content)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = text
    print(_render(payload))
    return _exit_for(verb, payload)


def _spoke_for_run(components: Any) -> Any:
    """The internal spoke over ``components``, served for one job run by hand."""
    from a2kay.serve import serve_internal_spoke  # noqa: PLC0415 — the server stack loads only for a job run

    return serve_internal_spoke(components)


def main(argv: list[str] | None = None, *, own_commands: Mapping[str, str] | None = None) -> int:
    """Run one a2kay verb from the command line. See the module docstring for the grammar.

    Global `--vault`/`--config`/`--instance` are parsed first (they must precede the
    `<slug> <verb>`). The verb runs here, this process owning the vault for the one call; or,
    when a server owns it, on that server (cli-through-the-server). A typed error returns
    its `kind` exit code; argparse usage errors exit 2 (raised as `SystemExit`).
    ``own_commands`` (name → one line) are listed by the top-level ``--help``.
    """
    argv = sys.argv[1:] if argv is None else argv
    # lenient: a pre-parser for the global options only; the rest goes to the verbs' strict parse_args below.
    globals_parser = argparse.ArgumentParser(add_help=False)
    _add_global_options(globals_parser)
    gopts, rest = globals_parser.parse_known_args(argv)

    parser, dispatch = _build_parser(own_commands)
    ns = parser.parse_args(rest)  # argparse exits 2 on unknown/missing
    # argparse dests, underscored so a verb's own `slug`/`leaf` parameter cannot
    # collide with them — not another object's private.
    verb = (ns._slug, ns._leaf)  # noqa: SLF001
    specs = dispatch[verb]
    kwargs = _collect_kwargs(ns, specs)
    try:
        components = build_components(gopts.instance, vault_root=gopts.vault, config_root=gopts.config)
    except NotAVaultError as exc:
        # Only `a2kay init` makes a vault (init-only-vaults D2): refuse, write nothing.
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    except OwnerConflictError:
        return _through_server(gopts, verb, _wire_args(kwargs, specs))
    # A job run by hand reaches the stores this process holds through a spoke opened for
    # the run; it cannot open them beside the owner lock (a2kay-1tga).
    components.admin_router.job_spoke = functools.partial(_spoke_for_run, components)
    try:
        router = next(r for r in components.routers if r.slug == verb[0])
        result = asyncio.run(getattr(router, verb[1])(**kwargs))
    except AppError as exc:
        return _render_error(exc)
    finally:
        components.close()
    payload = _payload(result)
    print(_render(payload))
    return _exit_for(verb, payload)


if __name__ == "__main__":
    raise SystemExit(main())
