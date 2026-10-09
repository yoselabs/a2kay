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
from a2effect.errors import AuthError, InfrastructureError, InputError, PolicyError
from pydantic import BaseModel

from a2kay.app import build_components
from a2kay.core.call_context import VERB_MARKER_ATTR
from a2kay.core.typed_errors import NotAVaultError, OwnerConflictError
from a2kay.verb_derivation import derive_cli_verbs

#: The verb kinds that change nothing in the vault (read-only-verbs), so may run beside an owner.
_READ_KINDS = frozenset({"read", "list"})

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
_SCALAR_TYPES = (str, int, float, bool, Path)


def _strip_optional(ann: Any) -> Any:
    """`T | None` / `Optional[T]` → `T`; other annotations pass through unchanged."""
    if isinstance(ann, types.UnionType) or typing.get_origin(ann) is typing.Union:
        non_none = [a for a in typing.get_args(ann) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return ann


def _analyze(pname: str, ann: Any) -> tuple[str, Any, bool, str | None]:
    """Resolve one param → `(flag, base_type, needs_json, help)`.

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
    return flag, base, not is_scalar, help_text


def _add_verb_flags(parser: argparse.ArgumentParser, fn: Any) -> list[tuple[str, bool, Any]]:
    """Add one CLI flag per verb parameter; return `(dest, needs_json, base_type)` specs.

    `dest` is the Python parameter name (`type_`), so the bound method is called by
    its real signature — the `Field(alias)` only shapes the user-facing flag.
    Required-ness follows the presence of a signature default. `get_type_hints`
    resolves the string annotations (the routers use `from __future__ import
    annotations`) including the `Field` metadata.
    """
    hints = typing.get_type_hints(fn, include_extras=True)
    specs: list[tuple[str, bool, Any]] = []
    for pname, param in inspect.signature(fn).parameters.items():
        if pname == "self" or param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        flag, base, needs_json, help_text = _analyze(pname, hints.get(pname, str))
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
        specs.append((pname, needs_json, base))
    return specs


def _collect_kwargs(ns: argparse.Namespace, specs: list[tuple[str, bool, Any]]) -> dict[str, Any]:
    """Namespace → verb kwargs, JSON-decoding container/model flags (and validating models)."""
    kwargs: dict[str, Any] = {}
    for pname, needs_json, base in specs:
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


def _render(result: Any) -> str:
    """Compact JSON of a verb result (pydantic model, list of models, or plain value)."""

    def dump(x: Any) -> Any:
        return x.model_dump(mode="json") if isinstance(x, BaseModel) else x

    if isinstance(result, BaseModel):
        payload: Any = dump(result)
    elif isinstance(result, (list, tuple)):
        payload = [dump(x) for x in result]
    else:
        payload = result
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


def _build_parser(components: Any) -> tuple[argparse.ArgumentParser, dict[tuple[str, str], tuple[Any, list[tuple[str, bool, Any]]]]]:
    """Build the two-level `<slug> <leaf>` parser + a `(slug, leaf) → (fn, specs)` map."""
    parser = argparse.ArgumentParser(prog="a2kay", description="a2kay knowledge-vault CLI")
    slug_sub = parser.add_subparsers(dest="_slug", required=True, metavar="<router>")
    dispatch: dict[tuple[str, str], tuple[Any, list[tuple[str, bool, Any]]]] = {}
    for router in components.routers:
        router_parser = slug_sub.add_parser(router.slug, help=f"{router.slug} verbs")
        leaf_sub = router_parser.add_subparsers(dest="_leaf", required=True, metavar="<verb>")
        for leaf, fn in derive_cli_verbs(router):
            verb_parser = leaf_sub.add_parser(leaf, help=(inspect.getdoc(fn) or "").split("\n", 1)[0] or None)
            dispatch[(router.slug, leaf)] = (fn, _add_verb_flags(verb_parser, fn))
    return parser, dispatch


def _sync_through_server(gopts: argparse.Namespace) -> int:
    """Hand `admin sync` to the server that owns the vault and print what its sync did."""
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.services.history_sync import request_sync, sync_result, wait_for_sync  # noqa: PLC0415

    layout = VaultLayout.resolve(gopts.instance, gopts.vault or Path.cwd(), gopts.config)
    status = wait_for_sync(layout.history_status_path, request_sync(layout.sync_request_path))
    if status is None:
        print("a2kay: the running server did not sync within 3 minutes — see its log", file=sys.stderr)
        return 1
    result = sync_result(status)
    print(_render(result))
    return _sync_exit(result)


def _sync_exit(result: Any) -> int:
    """A sync that left the owner something to fix exits non-zero, wherever it ran."""
    return 1 if getattr(result, "state", None) in _SYNC_NEEDS_OWNER else 0


_SYNC_NEEDS_OWNER = frozenset({"conflict", "blocked", "auth"})


def _exit_for(verb: tuple[str, str], result: Any) -> int:
    """Non-zero when an owner command found something to fix, so scripts can act on it."""
    if verb == ("admin", "sync"):
        return _sync_exit(result)
    if verb == ("admin", "verify_attachments"):
        return 1 if getattr(result, "problems", None) else 0
    if verb == ("graph", "doctor"):
        failing = [f for f in getattr(result, "schema_findings", ()) if f.severity in {"warn", "block"}]
        return 1 if failing or getattr(result, "broken_refs", None) else 0
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run one a2kay verb from the command line. See the module docstring for the grammar.

    Global `--vault`/`--config`/`--instance` are parsed first (they must precede the
    `<slug> <verb>`), so `build_components` can open the stores before the verb
    parser — which is derived from the live routers — is built. A typed error returns
    its `kind` exit code; argparse usage errors exit 2 (raised as `SystemExit`).
    """
    argv = sys.argv[1:] if argv is None else argv
    globals_parser = argparse.ArgumentParser(add_help=False)
    globals_parser.add_argument("--vault", type=Path, default=None)
    globals_parser.add_argument("--config", type=Path, default=None)
    globals_parser.add_argument("--instance", default="default")
    globals_parser.add_argument("--json", dest="_json", action="store_true")
    gopts, rest = globals_parser.parse_known_args(argv)

    conflict: OwnerConflictError | None = None
    try:
        components = build_components(gopts.instance, vault_root=gopts.vault, config_root=gopts.config)
    except NotAVaultError as exc:
        # Only `a2kay init` makes a vault (init-only-vaults D2): refuse, write nothing.
        print(f"a2kay: {exc}", file=sys.stderr)
        return 1
    except OwnerConflictError as exc:
        if [tok for tok in rest if not tok.startswith("-")][:2] == ["admin", "sync"]:
            # A running server owns the vault: ask it to sync (server-owned-history D36).
            return _sync_through_server(gopts)
        # Another process owns the vault. A read verb still runs, beside it, on the
        # owner's last commit (serve-single-owner); anything else is refused below.
        conflict = exc
        components = build_components(gopts.instance, vault_root=gopts.vault, config_root=gopts.config, reader=True)

    try:
        return _run_verb(components, rest, conflict)
    finally:
        # The stores and the owner lock go with the command, also when it runs in a
        # process that outlives it (a2kay-zki9).
        components.close()


def _run_verb(components: Any, rest: list[str], conflict: OwnerConflictError | None) -> int:
    parser, dispatch = _build_parser(components)
    ns = parser.parse_args(rest)  # argparse exits 2 on unknown/missing
    # argparse dests, underscored so a verb's own `slug`/`leaf` parameter cannot
    # collide with them — not another object's private.
    fn, specs = dispatch[(ns._slug, ns._leaf)]  # noqa: SLF001
    if conflict is not None and getattr(fn, VERB_MARKER_ATTR).kind not in _READ_KINDS:
        # Boot refusal, same contract as the serve path: another process holds the
        # vault's owner lock, so refuse cleanly on stderr with a non-zero exit — never
        # an opaque -32000. (Verb-execution errors below map to kind codes.)
        print(f"a2kay: {conflict}", file=sys.stderr)
        return 1
    kwargs = _collect_kwargs(ns, specs)
    try:
        result = asyncio.run(fn(**kwargs))
    except AppError as exc:
        return _render_error(exc)
    print(_render(result))
    return _exit_for((ns._slug, ns._leaf), result)  # noqa: SLF001


if __name__ == "__main__":
    raise SystemExit(main())
