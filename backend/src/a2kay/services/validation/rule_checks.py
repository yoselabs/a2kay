"""The rules a kind declares across fields and body: conditions, exactly_one, any_of, at_most_one, and the body policy."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, cast

from a2kay.core.schema import WARN_MISSING, is_unknown_thread
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.schema import CheckName, EntityType


def _has_content(value: object) -> bool:
    """Present with content: what a required field needs (required-means-content)."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(cast("list[object]", value))
    if isinstance(value, dict):
        return bool(cast("dict[str, object]", value))
    return True


def _has_section(body: str, heading: str) -> bool:
    return re.search(rf"^#{{1,6}}\s+{re.escape(heading)}\s*$", body, flags=re.MULTILINE) is not None


def check_conditions(schema: EntityType, frontmatter: Mapping[str, object], body: str | None) -> list[Finding]:
    """What a kind requires while a field has a value (ontology-v2 D9)."""
    out: list[Finding] = []
    held = {f.name: f.default for f in schema.fields if f.default is not None} | dict(frontmatter)
    # An absent field a holding rule already requires is a block: the advice counts only what the block lets through.
    blocked = {name for rule in schema.conditions if rule.holds(held) for name in rule.require}
    for rule in schema.conditions:
        if not rule.holds(held):
            continue
        why = f"required when {rule.describe()}"
        hint = f" — {rule.hint}" if rule.hint else ""
        out.extend(
            Finding("required_field", f"missing:{name} ({why}){hint}", field=name)
            for name in rule.require
            if not _has_content(frontmatter.get(name))
        )
        out.extend(
            Finding(WARN_MISSING[name], f"{name} is not given ({why}); name it so a later filing of the same one is recognised", field=name)
            for name in rule.warn
            if name in WARN_MISSING
            and (is_unknown_thread(frontmatter.get(name)) or (name not in blocked and not _has_content(frontmatter.get(name))))
        )
        if rule.require_one_of and not any(_has_content(frontmatter.get(name)) for name in rule.require_one_of):
            out.append(
                Finding("required_field", f"missing:one of {', '.join(rule.require_one_of)} ({why}){hint}", field=rule.require_one_of[0])
            )
        if rule.require_section and not _has_section(body or "", rule.require_section):
            out.append(Finding("missing_section", f"body needs a `## {rule.require_section}` section ({why})"))
        for name, banned in rule.disallow.items():
            value = frontmatter.get(name)
            if value in banned:
                check: CheckName = "invalid_status" if name == "status" else "invalid_value"
                out.append(Finding(check, f"{name}:{value!r} is not allowed when {rule.describe()}", field=name))
    return out


def check_exactly_one(schema: EntityType, frontmatter: Mapping[str, object]) -> list[Finding]:
    """An ``exactly_one`` rule: one of its fields has content, not none and not both (ADR 0062)."""
    out: list[Finding] = []
    for rule in schema.exactly_one:
        held = [name for name in rule.fields if _has_content(frontmatter.get(name))]
        if len(held) == 1:
            continue
        options = " or ".join(rule.fields)
        hint = f" — {rule.hint}" if rule.hint else ""
        if held:
            reason = f"give exactly one of {options}, not both: if you have a source, cite it{hint}"
            out.append(Finding("invalid_value", reason, field=held[-1]))
        else:
            out.append(Finding("required_field", f"missing:one of {options}{hint}", field=rule.fields[0]))
    return out


def check_any_of(schema: EntityType, frontmatter: Mapping[str, object]) -> list[Finding]:
    """An ``any_of`` rule: at least one of its fields has content (ADR 0065)."""
    out: list[Finding] = []
    for rule in schema.any_of_rules:
        if any(_has_content(frontmatter.get(name)) for name in rule.fields):
            continue
        hint = f" — {rule.hint}" if rule.hint else ""
        out.append(Finding("required_field", f"missing:one of {' or '.join(rule.fields)}{hint}", field=rule.fields[0]))
    return out


def check_at_most_one(schema: EntityType, frontmatter: Mapping[str, object]) -> list[Finding]:
    """An ``at_most_one`` rule: not more than one of its fields has content (ADR 0065)."""
    out: list[Finding] = []
    for rule in schema.at_most_one_rules:
        held = [name for name in rule.fields if _has_content(frontmatter.get(name))]
        if len(held) > 1:
            reason = f"give one of {' or '.join(rule.fields)}, not both: if you have a record, cite it; if not, say it is lost"
            out.append(Finding("invalid_value", reason, field=held[-1]))
    return out


def basis_findings(schema: EntityType, frontmatter: Mapping[str, object]) -> list[Finding]:
    """What the ``exactly_one``, ``any_of`` and ``at_most_one`` rules of ``schema`` find in ``frontmatter``:
    the provenance rules, checked alone so a delete can ask what its cascade would break before it writes."""
    return [*check_exactly_one(schema, frontmatter), *check_any_of(schema, frontmatter), *check_at_most_one(schema, frontmatter)]


def check_body_policy(schema: EntityType, frontmatter: Mapping[str, object], body: str) -> Iterable[Finding]:
    """Whether the body agrees with what the kind says its body is for.

    Only the two policies that assert something are checked; ``optional`` asserts
    nothing by definition. An ``expected`` body may stay empty while a condition
    declaring ``body: optional`` holds.
    """
    policy = schema.body_policy
    written = bool(body.strip())
    if policy == "none" and written:
        yield Finding("body_policy", f"body: {schema.name} is described by its fields (body: none); leave the body out", field="body")
    elif policy == "expected" and not written and not schema.body_may_be_empty(frontmatter):
        yield Finding("body_policy", body_expected(schema), field="body")


def body_expected(schema: EntityType) -> str:
    """The refusal of an empty body: what the body is for, and the states in which it may stay empty."""
    sections = body_sections(schema.guidance)
    shown = f" ({sections})" if sections else ""
    reason = f"body: {schema.name} content belongs in the body{shown}, which is empty (body: expected); write one"
    exceptions = [rule.state() for rule in schema.conditions if rule.body == "optional"]
    if exceptions:
        reason += " — or set " + "; or ".join(exceptions) + ", and the body may stay empty"
    return reason


def body_sections(guidance: str) -> str | None:
    """The sections a kind's guidance names for its body (``Body sections: A, B, C.``), else ``None``."""
    match = re.search(r"Body sections:\s*(.+?)\.(?:\s|$)", " ".join(guidance.split()))
    return match.group(1).strip() if match else None
