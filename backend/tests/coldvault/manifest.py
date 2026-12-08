"""What the cold vault holds, as data: entities, roles, canaries, computed ground truth.

The builder fills a `Manifest` while it writes files, so ground truth is computed from
the same values that went to disk and is never hand-typed beside them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from tests._helpers import as_list, untsv

#: The one `created`/`updated` stamp every node carries (C4): the migration wrote them all
#: in one run, so system time says nothing about domain time.
MIGRATION_STAMP = "2026-07-15T09:00:00Z"

_URI_RE = re.compile(r"kay://entity/([a-z][a-z0-9_]*)/([A-Za-z0-9._-]+)")
#: A bare `type/id` ref, as every mcp-wire-v2 result names an entity.
_REF_RE = re.compile(r"([a-z][a-z0-9_]*)/([A-Za-z0-9._-]+)")


@dataclass(frozen=True)
class Bare:
    """A frontmatter value the writer emits unquoted, verbatim.

    `date: 2026-07-03` unquoted reads back as a YAML `date` — the shape the migration
    left, and the one the graph index drops.
    """

    text: str


def stamped(type_: str, title: str | None, **more: object) -> dict[str, object]:
    """Frontmatter in the migrated shape: title, the kind's fields, `type`, one stamp."""
    head: dict[str, object] = {"title": title} if title is not None else {}
    return {**head, **more, "type": type_, "created": MIGRATION_STAMP, "updated": MIGRATION_STAMP}


@dataclass
class Entity:
    """One entity file the builder writes.

    `ref` is the canonical `type/id` the server answers with (`project/99`, never
    `project/099`). `fields` is the frontmatter in authored order, as written: an
    omitted field is absent here too, and a `Bare` value went to disk unquoted.
    """

    type: str
    id: str
    path: str
    fields: dict[str, object]
    body: str = ""
    sensitive: bool = False

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    def value(self, name: str) -> object:
        raw = self.fields.get(name)
        return raw.text if isinstance(raw, Bare) else raw


@dataclass
class Manifest:
    """The fixture's contents and every answer a question is graded against.

    `roles` names what questions ask about (`$robin_calls` in `questions.yml`): a
    role is one ref or a list of refs. `canaries` are strings that may appear only in
    sensitive content; `sensitive_names` are the fictional names that appear only in
    sensitive paths.
    """

    entities: dict[str, Entity] = field(default_factory=dict)
    roles: dict[str, list[str]] = field(default_factory=dict)
    canaries: set[str] = field(default_factory=set)
    sensitive_names: set[str] = field(default_factory=set)
    non_entity_files: dict[str, str] = field(default_factory=dict)

    def role(self, name: str, ref: str) -> None:
        self.roles.setdefault(name, []).append(ref)

    def add(self, entity: Entity) -> Entity:
        if entity.ref in self.entities:
            msg = f"cold vault: {entity.ref} written twice"
            raise ValueError(msg)
        self.entities[entity.ref] = entity
        return entity

    def of_type(self, type_: str) -> list[Entity]:
        return [e for e in self.entities.values() if e.type == type_]

    @property
    def sensitive_refs(self) -> set[str]:
        return {e.ref for e in self.entities.values() if e.sensitive}

    # --- grading -------------------------------------------------------------

    def resolve(self, value: object) -> object:
        """Replace `$role` strings (alone or in a list) with the role's refs."""
        if isinstance(value, str) and value.startswith("$"):
            return self.roles[value[1:]]
        if isinstance(value, list):
            out: list[object] = []
            for item in value:
                got = self.resolve(item)
                out.extend(got if isinstance(got, list) else [got])
            return out
        return value

    def canaries_in(self, raw: str) -> set[str]:
        lowered = raw.lower()
        hits = {c for c in self.canaries if c.lower() in lowered}
        hits |= {n for n in self.sensitive_names if n.lower() in lowered}
        return hits

    def leaks_in(self, raw: str) -> set[str]:
        """Every canary, sensitive name or sensitive ref anywhere in a response."""
        return self.canaries_in(raw) | (self.sensitive_refs & refs_in(raw))

    # --- fixture-shape helpers ----------------------------------------------

    def count(self, type_: str, **equals: str) -> int:
        return sum(1 for e in self.of_type(type_) if all(e.value(k) == v for k, v in equals.items()))

    def omitted(self, type_: str, name: str) -> int:
        return sum(1 for e in self.of_type(type_) if name not in e.fields)

    def alias_of(self, alias: str) -> list[str]:
        return [e.ref for e in self.entities.values() if (aliases := e.value("aliases")) and alias in as_list(aliases)]


def refs_in(raw: str) -> set[str]:
    """Every entity a response names: `kay://` uris anywhere, `{type, id}` objects, and any
    string that is a whole `type/id` ref (a link row's `ref`, an ancestor, a map's recent row).
    """
    found = {f"{t}/{i}" for t, i in _URI_RE.findall(raw)}
    try:
        data = untsv(json.loads(raw))
    except ValueError:
        return found
    found.update(ordered_refs(data, bare_uris=True))
    return found


def ordered_refs(data: object, *, bare_uris: bool = False) -> list[str]:
    """Refs in document order, one per occurrence: `uri`/`node_uri` keys, `{type, id}` objects and
    the `ref` of a row (a find row or a read, which send no `type` or `id`: a2kay-rded).

    A row with both a `uri` and a `type`+`id` counts once. A `ref` inside a link, an ancestor, a
    related row or a field value names a neighbour, not a row. `bare_uris` also takes uri strings
    and whole `type/id` strings under any key (link rows, ancestors) — the privacy sweep wants
    those; ranking does not.
    """
    out: list[str] = []

    def visit(node: object, *, row: bool = True) -> None:
        if isinstance(node, dict):
            ref = _row_ref(node, row_level=row)
            if ref is not None:
                out.append(ref)
            for key, value in node.items():
                if key in {"uri", "node_uri"}:
                    continue
                visit(value, row=row and key not in _NEIGHBOURS)
        elif isinstance(node, list):
            for item in node:
                visit(item, row=row)
        elif bare_uris and isinstance(node, str):
            out.extend(f"{t}/{i}" for t, i in _URI_RE.findall(node))
            whole = _REF_RE.fullmatch(node)
            if whole:
                out.append(f"{whole[1]}/{whole[2]}")

    visit(data)
    return out


#: The members whose `ref`s name a neighbour of the row that holds them.
_NEIGHBOURS = frozenset({"ancestors", "links", "related", "fields", "candidates", "nearest"})


def _row_ref(row: dict[str, object], *, row_level: bool = True) -> str | None:
    for key in ("uri", "node_uri"):
        value = row.get(key)
        if isinstance(value, str):
            match = _URI_RE.fullmatch(value)
            if match:
                return f"{match[1]}/{match[2]}"
    type_, id_ = row.get("type"), row.get("id")
    if isinstance(type_, str) and isinstance(id_, str | int) and not isinstance(id_, bool):
        return f"{type_}/{id_}"
    ref = row.get("ref")
    if row_level and isinstance(ref, str) and "edge" not in row and _REF_RE.fullmatch(ref):
        return ref
    return None
