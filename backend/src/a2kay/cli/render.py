from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, cast

from a2effect.errors import AuthError, InfrastructureError, InputError, PolicyError

from a2kay.core.lean_reply import wire_json

if TYPE_CHECKING:
    from a2effect import AppError

KIND_EXIT = {base.kind: base.cli_exit_code for base in (InputError, AuthError, PolicyError, InfrastructureError)}
BUG_EXIT = 70
_KIND_LABEL = {
    "input": "Input error",
    "auth": "Authentication required",
    "policy": "Not allowed",
    "infra": "Service unavailable",
    "bug": "Internal error",
}
_DETAILS_CHARS = 2_000
_SYNC_NEEDS_OWNER = frozenset({"conflict", "blocked", "auth", "failed"})


def render(payload: object, *, tsv: bool = False) -> str:
    return wire_json(payload, tsv=tsv)


def error_text(exc: AppError) -> str:
    kind = getattr(exc, "base_kind", None) or getattr(exc, "kind", "bug")
    label = _KIND_LABEL.get(kind, "Error")
    envelope = exc.to_envelope_dict()
    lines = [f"{label} ({envelope['code']}): {envelope['message']}"]
    raw = envelope.get("details")
    details: dict[str, object] = dict(cast("dict[str, object]", raw)) if isinstance(raw, dict) else {}
    found = details.pop("candidates", None)
    candidates: list[object] = found if isinstance(found, list) else []
    if candidates:
        for key in ("field", "argument", "text"):
            details.pop(key, None)
    lines += [
        f"  {candidate.get('ref')}  {candidate.get('title') or ''}".rstrip() for candidate in candidates if isinstance(candidate, dict)
    ]
    if envelope["hint"]:
        lines += ["", f"Hint: {envelope['hint']}"]
    if details:
        text = json.dumps(details, ensure_ascii=False, default=str, separators=(",", ":"))
        if len(text) > _DETAILS_CHARS:
            text = text[:_DETAILS_CHARS] + "… (cut)"
        lines.append(f"Details: {text}")
    return "\n".join(lines)


def render_error(exc: AppError) -> int:
    kind = getattr(exc, "base_kind", None) or getattr(exc, "kind", "bug")
    print(error_text(exc), file=sys.stderr)
    code = getattr(type(exc), "cli_exit_code", None)
    if code is None:
        code = KIND_EXIT.get(kind)
    return BUG_EXIT if code is None else code


WORK_DOWN = frozenset(
    {
        "shadowed_name",
        "source_lost",
        "source_unpicked",
        "provenance_predates",
        "job_kinds_missing",
        "broken_ref",
        "waiting_link",
        "unbound_link",
        "duplicate_body",
        "thread_missing",
        "excerpt_missing",
        "unresolved_deictic",
    }
)


def exit_for(verb: tuple[str, str], payload: object) -> int:
    found: dict[str, object] = payload if isinstance(payload, dict) else {}
    if verb == ("admin", "sync"):
        return 1 if found.get("state") in _SYNC_NEEDS_OWNER else 0
    if verb == ("admin", "verify_attachments"):
        return 1 if found.get("problems") else 0
    if verb == ("graph", "doctor"):
        raw = cast("list[object]", found.get("schema_findings") or [])
        findings = [cast("dict[str, object]", f) for f in raw if isinstance(f, dict)]
        failing = [f for f in findings if f.get("severity") in {"warn", "block"} and f.get("check") not in WORK_DOWN]
        return 1 if failing or found.get("broken_refs") or found.get("dependency_mismatches") else 0
    return 0


def print_notices(notices: list[str]) -> None:
    for notice in notices:
        print(notice, file=sys.stderr)


def print_server_result(
    verb: tuple[str, str],
    *,
    is_error: bool,
    structured: dict[str, object] | None,
    text: str,
    notices: list[str] | None = None,
    as_json: bool = False,
) -> int:
    code = _print_result(verb, is_error=is_error, structured=structured, text=text, as_json=as_json)
    print_notices(notices or [])
    return code


def _print_result(verb: tuple[str, str], *, is_error: bool, structured: dict[str, object] | None, text: str, as_json: bool) -> int:
    from a2kay.core.typed_errors import error_for  # noqa: PLC0415

    if is_error:
        raw_envelope = (structured or {}).get("error")
        envelope: dict[str, object] = raw_envelope if isinstance(raw_envelope, dict) else {}
        exc = error_for(envelope)
        if exc is not None:
            return render_error(exc)
        print(f"a2kay: {envelope.get('message') or text or 'the server reported an error'}", file=sys.stderr)
        return BUG_EXIT
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = text
    print(render(payload, tsv=not as_json))
    return exit_for(verb, payload)


__all__ = ["BUG_EXIT", "WORK_DOWN", "error_text", "exit_for", "print_notices", "print_server_result", "render", "render_error"]
