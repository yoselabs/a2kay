"""Aspects: a plugin's fields on another kind's entity (ADR 0042 item 11).

An aspect is declared by a plugin, as ``<plugin>.<aspect>`` (``crm.contact``): the kinds it
attaches to (``aspect_of``), its fields and some guidance (:class:`~a2kay.core.schema.Aspect`).
Its fields are written prefixed with the plugin's name (``crm.stage``) on the wire and on disk;
the aspect's file declares them without it.

Writing a field attaches the aspect and clearing its last field detaches it, so an entity's
``aspects:`` key is never written by an agent: :func:`attached` recomputes it from the fields on
every write. An aspect adds its own fields and narrows none: the kind's schema keeps its own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from lean_wire import is_empty

from a2kay.core.schema import Aspect, FieldSpec
from a2kay.core.schema.coerce import str_seq

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

    from a2kay.core.schema import EntityType


def plugin_of(key: str) -> str | None:
    """The plugin a field name is prefixed with (``crm`` for ``crm.stage``), or ``None`` for a bare name."""
    prefix, dot, _rest = key.partition(".")
    return prefix if dot and prefix else None


def parse_aspect(stem: str, raw: Mapping[str, object]) -> tuple[Aspect | None, list[str]]:
    """The aspect a file declares, and the findings about it; ``None`` when it is not one.

    ``stem`` is the file's name without ``.yml``: ``<plugin>.<aspect>``. A declared field name
    is prefixed with the plugin unless it already is.
    """
    plugin, dot, short = stem.partition(".")
    if not (plugin and dot and short):
        return None, [f"{stem}:aspect_name — an aspect file is named <plugin>.<aspect>.yml"]
    findings: list[str] = []
    fields: list[FieldSpec] = []
    declared = raw.get("fields")
    for item in cast("list[object]", declared) if isinstance(declared, list) else ():
        try:
            spec = FieldSpec.model_validate(item)
        except ValueError:
            findings.append(f"{stem}:unreadable_field")
            continue
        name = spec.name if spec.name.startswith(f"{plugin}.") else f"{plugin}.{spec.name}"
        # An aspect's field is optional and has no default: an entity that is not a contact reads
        # as it was, whatever the plugin would want of one that is.
        fields.append(spec.model_copy(update={"name": name, "required": False, "default": None, "aspects": (stem,)}))
    targets = str_seq(raw.get("aspect_of"))
    if not targets:
        findings.append(f"{stem}:no_aspect_of — name the kinds it attaches to")
    guidance = str(raw.get("guidance") or "")
    return Aspect(name=stem, aspect_of=targets, guidance=guidance, fields=tuple(fields)), findings


def with_aspects(schema: EntityType, aspects: Iterable[Aspect]) -> EntityType:
    """``schema`` with the fields of every aspect that attaches to it, each marked with its aspects.

    A field two aspects of one plugin both declare is one field, held by both.
    """
    added: dict[str, FieldSpec] = {}
    own = {f.name for f in schema.fields}
    for aspect in aspects:
        if not aspect.attaches_to(schema.name):
            continue
        for spec in aspect.fields:
            if spec.name in own:
                continue
            held = added.get(spec.name)
            added[spec.name] = held.model_copy(update={"aspects": (*held.aspects, aspect.name)}) if held is not None else spec
    return schema.model_copy(update={"fields": (*schema.fields, *added.values())}) if added else schema


def attached(
    fields: Mapping[str, object], schema: EntityType, *, held: Iterable[str] = (), installed: Collection[str] | None = None
) -> list[str]:
    """The aspects ``fields`` attaches on ``schema``: those with at least one field that has a value.

    ``held`` are the aspects the entity already lists. One whose plugin is not in ``installed`` is
    no aspect of the schema, and stays while a field of its plugin has a value: a write must not
    forget it, or a reinstalled plugin would find its contacts unmarked.
    """
    names: list[str] = []
    for spec in schema.fields:
        if spec.aspects and not is_empty(fields.get(spec.name)):
            names.extend(a for a in spec.aspects if a not in names)
    if installed is not None:
        for name in held:
            plugin = plugin_of(name)
            if plugin is None or plugin in installed or name in names:
                continue
            if any(k.startswith(f"{plugin}.") and not is_empty(v) for k, v in fields.items()):
                names.append(name)
    return names


def aspect_fields(schema: EntityType | None, aspect: str | None = None) -> list[str]:
    """Names of ``schema``'s aspect fields: of one aspect, or of every aspect."""
    if schema is None:
        return []
    return [f.name for f in schema.fields if f.aspects and (aspect is None or aspect in f.aspects)]


def removed_keys(fields: Iterable[str], installed: Collection[str]) -> list[str]:
    """The prefixed keys among ``fields`` whose plugin is not installed: data kept, owned by nothing."""
    return [k for k in fields if (plugin := plugin_of(k)) is not None and plugin not in installed]


__all__ = ["aspect_fields", "attached", "parse_aspect", "plugin_of", "removed_keys", "with_aspects"]
