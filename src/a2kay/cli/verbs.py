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
import inspect
import json
import sys
import types
import typing
from pathlib import Path
from typing import Any

from a2effect import AppError
from pydantic import BaseModel

from a2kay.app import ROUTER_TYPES, build_components
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError
from a2kay.verb_derivation import derive_cli_verbs

# kind → CLI exit code (ADR 0004). `input` collides with argparse's own usage-error
# code 2 by design (both are "bad input").
_KIND_EXIT = {"input": 2, "auth": 77, "policy": 77, "infra": 75, "bug": 70}
_KIND_LABEL = {
    "input": "Input error",
    "auth": "Authentication required",
    "policy": "Not allowed",
    "infra": "Service unavailable",
    "bug": "Internal error",
}
_SCALAR_TYPES = (str, int, float, bool, Path)
#: One verb parameter: its Python name, whether its flag carries JSON, its base type, and the
#: name the MCP tool takes it by (the `Field` alias, `type` for `type_`).
_Spec = tuple[str, bool, Any, str]


def _strip_optional(ann: Any) -> Any:
    """`T | None` / `Optional[T]` → `T`; other annotations pass through unchanged."""
    if isinstance(ann, types.UnionType) or typing.get_origin(ann) is typing.Union:
        non_none = [a for a in typing.get_args(ann) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return ann


def _analyze(pname: str, ann: Any) -> tuple[str, Any, bool, str | None, str]:
    """Resolve one param → `(flag, base_type, needs_json, help, wire name)`.

    Honors `Annotated[..., Field(alias=)]` for the flag name (`type_`→`--type`) and
    `Field(description=)` for help; falls back to the param name (`_`→`-`). A base
    type outside the scalar set (`list`/`dict`/`tuple`/`set`/a `BaseModel`) is taken
    as a single JSON-string flag (`needs_json`).
    """
    alias: str | None = None
    help_text: str | None = None
    if hasattr(ann, "__metadata__"):  # Annotated[base, FieldInfo, ...]
        for meta in ann.__metadata__:
            alias = alias or getattr(meta, "alias", None)
            help_text = help_text or getattr(meta, "description", None)
        ann = ann.__origin__
    base = _strip_optional(ann)
    flag = f"--{(alias or pname).replace('_', '-')}"
    is_scalar = isinstance(base, type) and issubclass(base, _SCALAR_TYPES)
    return flag, base, not is_scalar, help_text, alias or pname


def _add_verb_flags(parser: argparse.ArgumentParser, fn: Any) -> list[_Spec]:
    """Add one CLI flag per verb parameter; return its `(dest, needs_json, base_type, wire)` specs.

    `dest` is the Python parameter name (`type_`), so the bound method is called by
    its real signature — the `Field(alias)` only shapes the user-facing flag.
    Required-ness follows the presence of a signature default. `get_type_hints`
    resolves the string annotations (the routers use `from __future__ import
    annotations`) including the `Field` metadata.
    """
    hints = typing.get_type_hints(fn, include_extras=True)
    specs: list[_Spec] = []
    for pname, param in inspect.signature(fn).parameters.items():
        if pname == "self" or param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        flag, base, needs_json, help_text, wire = _analyze(pname, hints.get(pname, str))
        required = param.default is inspect.Parameter.empty
        default = None if required else param.default
        if base is bool and not needs_json:
            parser.add_argument(flag, dest=pname, action=argparse.BooleanOptionalAction, default=default, required=required, help=help_text)
        elif needs_json:
            # No default here: a flag left out is left out of the call, so the verb's own
            # default applies, and a string default is never decoded as JSON.
            parser.add_argument(flag, dest=pname, default=None, required=required, help=help_text or "a JSON value")
        else:
            typ = base if base in (int, float, Path) else str
            parser.add_argument(flag, dest=pname, type=typ, default=default, required=required, help=help_text)
        specs.append((pname, needs_json, base, wire))
    return specs


def _collect_kwargs(ns: argparse.Namespace, specs: list[_Spec]) -> dict[str, Any]:
    """Namespace → verb kwargs, JSON-decoding container/model flags (and validating models)."""
    kwargs: dict[str, Any] = {}
    for pname, needs_json, base, _wire in specs:
        val = getattr(ns, pname)
        if needs_json and val is None:
            continue
        if needs_json and isinstance(val, str):
            try:
                val = json.loads(val)
            except json.JSONDecodeError as exc:
                print(f"a2kay: --{pname.replace('_', '-')}: invalid JSON ({exc})", file=sys.stderr)
                raise SystemExit(2) from exc
            if isinstance(base, type) and issubclass(base, BaseModel):
                val = base.model_validate(val)
        kwargs[pname] = val
    return kwargs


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
    override = getattr(type(exc), "cli_exit_code", None)
    return override if override is not None else _KIND_EXIT.get(kind, 70)


def _build_parser() -> tuple[argparse.ArgumentParser, dict[tuple[str, str], list[_Spec]]]:
    """Build the two-level `<slug> <leaf>` parser + a `(slug, leaf) → specs` map.

    From the router classes, so a command parses without opening the vault, whoever runs it.
    """
    parser = argparse.ArgumentParser(prog="a2kay", description="a2kay knowledge-vault CLI")
    slug_sub = parser.add_subparsers(dest="_slug", required=True, metavar="<router>")
    dispatch: dict[tuple[str, str], list[_Spec]] = {}
    for router in ROUTER_TYPES:
        router_parser = slug_sub.add_parser(router.slug, help=f"{router.slug} verbs")
        leaf_sub = router_parser.add_subparsers(dest="_leaf", required=True, metavar="<verb>")
        for leaf, fn in derive_cli_verbs(router):
            verb_parser = leaf_sub.add_parser(leaf, help=(inspect.getdoc(fn) or "").split("\n", 1)[0] or None)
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


def _wire_args(kwargs: dict[str, Any], specs: list[_Spec]) -> dict[str, Any]:
    """Verb kwargs as the CLI endpoint's tool takes them: by wire name, as JSON data."""
    wire = {pname: name for pname, _json, _base, name in specs}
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
        return _KIND_EXIT["bug"]
    text = "".join(getattr(block, "text", "") for block in result.content)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = text
    print(_render(payload))
    return _exit_for(verb, payload)


def main(argv: list[str] | None = None) -> int:
    """Run one a2kay verb from the command line. See the module docstring for the grammar.

    Global `--vault`/`--config`/`--instance` are parsed first (they must precede the
    `<slug> <verb>`). The verb runs here, this process owning the vault for the one call; or,
    when a server owns it, on that server (cli-through-the-server). A typed error returns
    its `kind` exit code; argparse usage errors exit 2 (raised as `SystemExit`).
    """
    argv = sys.argv[1:] if argv is None else argv
    globals_parser = argparse.ArgumentParser(add_help=False)
    globals_parser.add_argument("--vault", type=Path, default=None)
    globals_parser.add_argument("--config", type=Path, default=None)
    globals_parser.add_argument("--instance", default="default")
    globals_parser.add_argument("--json", dest="_json", action="store_true")
    gopts, rest = globals_parser.parse_known_args(argv)

    parser, dispatch = _build_parser()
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
