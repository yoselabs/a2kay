"""OntologyStore — read/write EntityType YAML files from the vault's ontology dir.

Layout (ADR 0014): ``<vault>/.a2kay/ontology/<type>.yml``;
:class:`~a2kay.core.layout.VaultLayout` names it. A kind is that one file
(kinds-without-templates).

The store loads every YAML at startup; ``ValidationService`` and every router read
it live, so a kind registered, changed or reloaded is seen everywhere at once. Writes
go through the store (not direct file IO) so that the in-memory view and the on-disk
view stay aligned.

File_pattern collisions are checked HERE (the router
delegates), keeping the policy in one place. Per ADR 0012 D2 (hard-enforced
file_pattern), collisions raise; never silently win.
"""

from __future__ import annotations

import functools
import io
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from pydantic import ValidationError
from ruamel.yaml.error import YAMLError
from yaml_merge import merge_into

from a2kay.core.aspects import parse_aspect, with_aspects
from a2kay.core.coerce import str_seq
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import Aspect, EntityType, FieldSpec, InlineKind, expand_inline_fields, field_type_clashes, inherit_fields
from a2kay.core.typed_errors import OntologyInvalidError, UnknownTypeError
from a2kay.core.write_scope import WriteScope

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.layout import VaultLayout

# Written like frontmatter: comments kept, the same indent, a double-spaced string quoted.
_YAML = round_trip_yaml()


def require_type(schemas: dict[str, EntityType], type_: str) -> EntityType:
    """Return the ``EntityType`` for ``type_``, or raise a self-correcting error.

    The single "type not registered" path (surface-hardening F4): when ``type_``
    is absent from ``schemas`` it raises :class:`UnknownTypeError` carrying the
    sorted registered-type set in ``details`` so an agent corrects from the error
    alone, without a second exploratory round-trip. All five former bare
    ``NotFoundError(f"type not registered: …")`` sites converge here.
    """
    schema = schemas.get(type_)
    if schema is None:
        # A plugin kind is `plugin.kind`; the bare name finds it when only one plugin has it.
        named = sorted(name for name in schemas if name.endswith(f".{type_}"))
        if len(named) == 1:
            return schemas[named[0]]
        if named:
            msg = f"ambiguous_type: {type_} is {', '.join(named)}; use the full name"
            raise UnknownTypeError(msg, details={"type": type_, "candidates": named, "registered": sorted(schemas)})
        msg = f"unknown_type: {type_}"
        raise UnknownTypeError(
            msg,
            details={"type": type_, "registered": sorted(schemas)},
        )
    return schema


def _refuse_field_clashes(schemas: Iterable[EntityType]) -> None:
    """Refuse an ontology in which one field name has two types, naming both kinds (ADR 0042 item 14)."""
    clashes = field_type_clashes(schemas)
    if clashes:
        first = clashes[0]
        msg = first.describe() + ("" if len(clashes) == 1 else f" (and {len(clashes) - 1} more)")
        raise OntologyInvalidError(
            msg,
            details={
                "check": "field_type_clash",
                "violations": [{"field": c.field, "kinds": [c.kind, c.other_kind], "types": [c.type, c.other_type]} for c in clashes],
            },
        )


#: Kinds the engine itself names (ADR 0037). Packaged with a2kay, registered on every
#: vault, overridable, never deletable. A core inline kind would sit in `inline_kinds`,
#: never in `schemas`; there is none since `statement` moved to the kernel plugin.
CORE_KINDS: frozenset[str] = frozenset({"ask", "profile"})


def _core_ontology_dir() -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "core" / "ontology"


@functools.cache
def base_fields() -> tuple[FieldSpec, ...]:
    """The fields every kind inherits, from the core ``base`` definition (strict-kind-fields).

    Read from the package, not the vault: ``base`` is not a kind, so it is neither
    installed nor overridden as one. A kind overrides one field by declaring it.
    """
    raw = cast("dict[str, list[object]]", _YAML.load((_core_ontology_dir().parent / "base.yml").read_text(encoding="utf-8")))
    return tuple(FieldSpec.model_validate(f) for f in raw.get("fields") or ())


def _route_findings(schemas: dict[str, EntityType]) -> list[str]:
    """A finding for each route of a kind that names a kind, field or class the ontology lacks (ADR 0068)."""
    from a2kay.services.query_filter import route_problem  # noqa: PLC0415 — query_filter reads this module's `require_type`

    return [
        f"{name}:route:{route.ask!r}: {problem}"
        for name, schema in schemas.items()
        for route in schema.routes
        if (problem := route_problem(schemas, route))
    ]


@functools.lru_cache(maxsize=1024)
def _parse_kind(stem: str, data: bytes) -> tuple[EntityType | InlineKind | None, tuple[str, ...]]:
    """One ontology file's kind and its findings, from the file's name and bytes.

    Cached on the bytes: every vault installs the same plugin files, and a server reloads its
    ontology on every hand edit, so the same document would otherwise be parsed and
    validated again each time. The models are frozen, so one parse can be shared; the write
    path never reads this, it re-reads the file to keep its comments.
    """
    # A YAML syntax error used to escape here and take the whole ontology with it —
    # every type in the directory unloadable because one file had a bad indent. It is
    # a finding about that file, like any other.
    text = data.decode("utf-8")
    try:
        raw = _YAML.load(text)
    except YAMLError:
        raw = None
    if not isinstance(raw, dict):
        if raw is not None or not text.strip():
            return None, ()
        return None, (f"{stem}:unparsable",)
    raw = cast("dict[str, object]", raw)
    name = raw.get("name", stem)
    reasons = [f"{name}:{reason}" for reason in validate_type_definition(raw)]
    try:
        if raw.get("storage") == "inline":
            return InlineKind.model_validate(raw), tuple(reasons)
        return EntityType.model_validate(raw), tuple(reasons)
    except ValidationError as exc:
        # One unreadable file must not take the whole ontology down with it — the same
        # totality the frontmatter readers keep (AGENTS.md §2). It becomes a finding,
        # next to the meta-schema's, and the walk continues.
        reasons.append(f"{name}:unreadable:{exc.error_count()} error(s)")
        return None, tuple(reasons)


class OntologyStore:
    """In-memory schema registry backed by YAML files.

    Construct once per instance; call ``load()`` to populate from disk and
    ``upsert()`` / ``delete()`` to mutate (auto-persists). The store is the
    single writer to the ontology directory.
    """

    def __init__(self, dir_: Path, vault: Path | None = None, *, aspects_dir: Path | None = None, marker: Path | None = None) -> None:
        self._dir = dir_
        self._vault = vault
        self._aspects_dir = aspects_dir
        self._marker = marker
        self._schemas: dict[str, EntityType] = {}
        self._inline: dict[str, InlineKind] = {}
        self._aspects: dict[str, Aspect] = {}
        self._installed: frozenset[str] = frozenset()
        self._load_findings: list[str] = []

    @classmethod
    def for_layout(cls, layout: VaultLayout) -> OntologyStore:
        """The vault's ontology, where its layout says it is."""
        return cls(dir_=layout.ontology_dir, vault=layout.vault_root, aspects_dir=layout.aspects_dir, marker=layout.plugin_marker)

    @property
    def schemas(self) -> dict[str, EntityType]:
        return dict(self._schemas)

    @property
    def inline_kinds(self) -> dict[str, InlineKind]:
        """Kinds stored inside their owner's frontmatter (ADR 0038), by name."""
        return dict(self._inline)

    @property
    def aspects(self) -> dict[str, Aspect]:
        """The aspects the installed plugins declare, by their ``plugin.aspect`` name."""
        return dict(self._aspects)

    def aspects_for(self, kind: str) -> list[Aspect]:
        """The aspects that may attach to ``kind``, by name."""
        return sorted((a for a in self._aspects.values() if a.attaches_to(kind)), key=lambda a: a.name)

    def installed_plugins(self) -> frozenset[str]:
        """The plugins this vault has: those its marker lists and those that declare an aspect here."""
        return self._installed

    @property
    def vault(self) -> Path | None:
        """The vault root this ontology belongs to (None for vault-less stores)."""
        return self._vault

    def get(self, type_: str) -> EntityType:
        return require_type(self._schemas, type_)

    def names(self) -> list[str]:
        return sorted(self._schemas)

    # --- IO ---------------------------------------------------------------

    def load(self) -> None:
        """Populate from `<dir>/*.yml`, then add every core kind the vault did not define.

        A vault type that violates the meta-schema is still loaded (best-effort) but
        recorded in :meth:`load_findings` rather than silently accepted (Change 2 D-3).

        Core kinds (ADR 0037) are the ones the engine itself names. They register whether
        or not the vault's plugin installed them, and a vault definition of one wins — so a
        vault can move its kernel, but can never be without one.

        Inline kinds load first so every file kind's ``list[<inline kind>]`` field can be
        expanded with the one that wins, whichever directory it came from.

        Built aside and swapped in at the end: under ``serve`` the watcher reloads a
        hand-edited kind while verbs are reading, and a reader must see the old ontology
        or the new one, never a half-loaded one.
        """
        schemas: dict[str, EntityType] = {}
        inline: dict[str, InlineKind] = {}
        findings: list[str] = []
        if self._dir.exists():
            for path in sorted(self._dir.glob("*.yml")):
                self._load_file(path, schemas, inline, findings)
        for path in sorted(_core_ontology_dir().glob("*.yml")):
            if path.stem not in schemas and path.stem not in inline:
                self._load_file(path, schemas, inline, findings)
        aspects = self._load_aspects(findings)
        base = base_fields()
        for name, schema in list(schemas.items()):
            expanded, missing = expand_inline_fields(schema, inline)
            findings.extend(f"{name}:unknown_inline_kind:{kind}" for kind in missing)
            schemas[name] = with_aspects(inherit_fields(expanded, base), aspects.values())
        findings.extend(
            f"{a.name}:unknown_kind:{target}"
            for a in aspects.values()
            for target in a.aspect_of
            if not any(n == target or n.endswith(f".{target}") for n in schemas)
        )
        _refuse_field_clashes(schemas.values())
        findings.extend(_route_findings(schemas))
        self._schemas, self._inline, self._aspects, self._load_findings = schemas, inline, aspects, findings
        self._installed = frozenset({*self._marker_plugins(), *(a.plugin for a in aspects.values())})

    def _load_aspects(self, findings: list[str]) -> dict[str, Aspect]:
        """Every aspect file of the vault; a file that is no aspect is a finding and the walk goes on."""
        aspects: dict[str, Aspect] = {}
        if self._aspects_dir is None or not self._aspects_dir.exists():
            return aspects
        for path in sorted(self._aspects_dir.glob("*.yml")):
            try:
                raw = _YAML.load(path.read_text(encoding="utf-8"))
            except YAMLError:
                raw = None
            if not isinstance(raw, dict):
                findings.append(f"{path.stem}:unparsable")
                continue
            aspect, reasons = parse_aspect(path.stem, cast("dict[str, object]", raw))
            findings.extend(reasons)
            if aspect is not None:
                aspects[aspect.name] = aspect
        return aspects

    def _marker_plugins(self) -> list[str]:
        """The plugins the vault's marker (``.a2kay/plugin.yml``) lists as installed."""
        if self._marker is None or not self._marker.is_file():
            return []
        try:
            raw = _YAML.load(self._marker.read_text(encoding="utf-8"))
        except YAMLError:
            return []
        return list(str_seq(raw.get("installed"))) if isinstance(raw, dict) else []

    def _load_file(self, path: Path, schemas: dict[str, EntityType], inline: dict[str, InlineKind], findings: list[str]) -> None:
        kind, reasons = _parse_kind(path.stem, path.read_bytes())
        findings.extend(reasons)
        if isinstance(kind, InlineKind):
            inline[kind.name] = kind
        elif kind is not None:
            schemas[kind.name] = kind

    def load_findings(self) -> list[str]:
        """Meta-schema violations found during the last :meth:`load` (empty when clean)."""
        return list(self._load_findings)

    def _persist(self, schema: EntityType) -> None:
        # Render fully to a string *before* touching the file, then write
        # atomically — a render error never truncates the existing definition,
        # and a crash mid-write never leaves a partial `.yml` (bug: was
        # `open("w")` + dump, which truncated before rendering).
        #
        # The render goes THROUGH the file that is already there, so a comment a
        # human wrote about their own type survives every `upsert`. Without this the
        # model's plain dict replaces the document and the comments are gone — the
        # same loss `81df908` fixed for frontmatter, which was live here until now.
        target = self._dir / f"{schema.name}.yml"
        buf = io.StringIO()
        _YAML.dump(merge_into(self._read_document(target), schema.model_dump(mode="json", by_alias=True)), buf)
        atomic_write_text(target, buf.getvalue())
        WriteScope.touched(str(target))

    def _read_document(self, path: Path) -> object:
        """The file's parsed document, or ``None`` when there is nothing to preserve.

        Unreadable is the same answer as absent on purpose: a file this store cannot
        parse has no structure worth merging into, and refusing to write would leave
        the type unregisterable until a human fixed a file they may not have written.
        """
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                return _YAML.load(fh)
        except YAMLError:
            return None

    # --- mutations --------------------------------------------------------

    def upsert(self, schema: EntityType) -> None:
        """Register or replace ``schema``. Enforces the file_pattern rule."""
        # Expand inline-kind fields so a directly-constructed schema is stored with the
        # same effective shape as a loaded one. A field naming an inline kind that does
        # not exist is refused: the type would validate none of its items.
        schema, missing = expand_inline_fields(schema, self._inline)
        if missing:
            msg = f"unknown_inline_kind: {schema.name} has a field of inline kind {missing[0]!r}, which is not defined"
            raise OntologyInvalidError(msg, details={"type": schema.name, "check": "unknown_inline_kind"})
        schema = with_aspects(inherit_fields(schema, base_fields()), self._aspects.values())
        self._check_file_pattern_unique(schema)
        _refuse_field_clashes([schema, *(s for n, s in self._schemas.items() if n != schema.name)])
        self._schemas[schema.name] = schema
        self._persist(schema)

    def delete(self, type_: str) -> None:
        require_type(self._schemas, type_)
        if type_ in CORE_KINDS:
            msg = f"core_kind: {type_} is a kind a2kay itself depends on; override its definition, never delete it"
            raise OntologyInvalidError(msg, details={"type": type_, "check": "core_kind"})
        del self._schemas[type_]
        target = self._dir / f"{type_}.yml"
        if target.exists():
            target.unlink()
            WriteScope.touched(str(target))

    # --- policy -----------------------------------------------------------

    def _check_file_pattern_unique(self, schema: EntityType) -> None:
        """Two types cannot resolve to the same pattern string, root or nested."""
        mine = set(schema.placement.patterns())
        for name, existing in self._schemas.items():
            if name == schema.name:
                continue
            shared = mine & set(existing.placement.patterns())
            if shared:
                msg = f"file_pattern collision: {schema.name!r} vs existing {name!r} both use {min(shared)!r}"
                raise OntologyInvalidError(msg, details={"type": schema.name, "check": "file_pattern_collision"})
