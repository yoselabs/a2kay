"""``link_format`` and ``link_target``: whether a link field's values are links to a kind the field takes (ADR 0038)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.link import Link, iter_links
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse as parse_uri
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.validation.results import RefResolver


def check_links(schema: EntityType, fields: Mapping[str, object], resolver: RefResolver | None) -> list[Finding]:
    """``link_format`` for a value that cannot be read as a link; ``link_target`` for a link
    whose target is of a kind its field does not take (ADR 0038). A link to nothing is
    neither: a forward reference is allowed.

    The target is the link's own ``type/id`` when it names one. A name is judged by what it
    matches: one match among the accepted kinds is fine, several are ``ambiguous_ref`` (the
    write path's refusal, not this check's), and none there but exactly one outside them is
    a link to the wrong kind.
    """
    out: list[Finding] = []
    for where, spec, value in iter_links(schema.fields, fields):
        if not isinstance(value, Link):
            out.append(Finding("link_format", f"{where}:{value!r} is not a link — write type/id or a name", field=where))
            continue
        kinds = spec.link_kinds
        if kinds is None:
            continue
        target = value.ref if value.ref is not None else _only_match_outside(value.text, kinds, schema.name, resolver)
        if target is not None and target.type not in kinds:
            takes = " or ".join(sorted(kinds))
            facts = {"ref": target.anchor, "actual_kind": target.type, "accepted_kinds": sorted(kinds)}
            out.append(Finding("link_target", f"{where}:takes a {takes}, got a {target.type} ({value.anchor})", field=where, facts=facts))
    return out


def _only_match_outside(text: str, kinds: frozenset[str], source_type: str, resolver: RefResolver | None) -> EntityURI | None:
    """The one entity ``text`` names, when nothing among ``kinds`` answers to it."""
    if resolver is None:
        return None
    inside, candidates = resolver.resolve(text, source_type, kinds=kinds)
    if inside is not None or candidates:
        return None
    uri, _ = resolver.resolve(text, source_type)
    if uri is None:
        return None
    try:
        return parse_uri(uri)
    except InvalidArgumentError:
        return None
