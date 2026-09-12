"""OntologyStore — read/write EntityType YAML files from a per-instance config dir.

Layout (per ADR 0011):

    $A2KAY_CONFIG_HOME/a2kay/<instance>/ontology/<type>.yml

The store loads every YAML at startup and feeds schemas into the
ValidationService. Writes go through the store (not direct file IO) so that
the in-memory view and the on-disk view stay aligned.

File_pattern collisions and template existence are checked HERE (the router
delegates), keeping the policy in one place. Per ADR 0012 D2 (hard-enforced
file_pattern), collisions raise; never silently win.
"""

from __future__ import annotations

import io
import os
import shutil
from pathlib import Path
from typing import Any, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, FieldSpec, ProjectionSpec, RelationSpec, apply_conventions
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    TemplateMissingError,
    UnknownTypeError,
)

_YAML = YAML(typ="rt")
_YAML.preserve_quotes = True
_YAML.indent(mapping=2, sequence=4, offset=2)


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
        msg = f"unknown_type: {type_}"
        raise UnknownTypeError(
            msg,
            details={"reason": "unknown_type", "type": type_, "registered": sorted(schemas)},
        )
    return schema


def default_config_root() -> Path:
    """Resolve a2kay's config base: `$A2KAY_CONFIG_HOME`, else the XDG config dir.

    The a2kay-specific `a2kay/<instance>/` derived tree hangs off this base (see
    :class:`~a2kay.core.layout.VaultLayout`), so the base itself is the bare config
    home — no app suffix.
    """
    env = os.environ.get("A2KAY_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return Path.home() / ".config"


def legacy_config_root() -> Path:
    """The pre-eviction config base, when a2kay's derived tree lived under an
    a2kit-named home (`$A2KIT_CONFIG_HOME`, else `$XDG_CONFIG_HOME/a2kit`, else
    `~/.config/a2kit`). Used only by the one-time :func:`migrate_legacy_config` move.
    """
    env = os.environ.get("A2KIT_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "a2kit"
    return Path.home() / ".config" / "a2kit"


def migrate_legacy_config(config_root: Path) -> Path | None:
    """One-time relocation of a2kay's derived tree out of the old a2kit-named home.

    Both the old and new layouts keep the data under a `a2kay/` namespace dir, so this
    moves ``<legacy_root>/a2kay`` → ``<config_root>/a2kay`` (carrying the instance
    DuckDBs, registry, trust). Guarded: only when the source exists, the destination
    does not, and they differ — so it runs at most once and never clobbers new data.
    Returns the destination it moved to, else ``None``.
    """
    src = legacy_config_root() / "a2kay"
    dst = config_root / "a2kay"
    if not src.exists() or dst.exists() or src.resolve() == dst.resolve():
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return dst


def ontology_dir_for(instance: str, root: Path | None = None) -> Path:
    return (root or default_config_root()) / "a2kay" / instance / "ontology"


class OntologyStore:
    """In-memory schema registry backed by YAML files.

    Construct once per instance; call ``load()`` to populate from disk and
    ``upsert()`` / ``delete()`` to mutate (auto-persists). The store is the
    single writer to the ontology directory.
    """

    def __init__(self, dir_: Path, vault: Path | None = None) -> None:
        self._dir = dir_
        self._vault = vault
        self._schemas: dict[str, EntityType] = {}
        self._load_findings: list[str] = []

    @classmethod
    def for_instance(cls, instance: str, vault: Path, root: Path | None = None) -> OntologyStore:
        return cls(dir_=ontology_dir_for(instance, root), vault=vault)

    @property
    def schemas(self) -> dict[str, EntityType]:
        return dict(self._schemas)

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
        """Populate from `<dir>/*.yml`. Missing dir → empty registry.

        A vault type that violates the meta-schema is still loaded (best-effort) but
        recorded in :meth:`load_findings` rather than silently accepted (Change 2 D-3).
        """
        self._schemas.clear()
        self._load_findings.clear()
        if not self._dir.exists():
            return
        for path in sorted(self._dir.glob("*.yml")):
            with path.open("r", encoding="utf-8") as fh:
                raw = _YAML.load(fh)
            if not isinstance(raw, dict):
                continue
            for reason in validate_type_definition(raw):
                self._load_findings.append(f"{raw.get('name', path.stem)}:{reason}")
            schema = _from_yaml(raw)
            self._schemas[schema.name] = schema

    def load_findings(self) -> list[str]:
        """Meta-schema violations found during the last :meth:`load` (empty when clean)."""
        return list(self._load_findings)

    def _persist(self, schema: EntityType) -> None:
        # Render fully to a string *before* touching the file, then write
        # atomically — a render error never truncates the existing definition,
        # and a crash mid-write never leaves a partial `.yml` (bug: was
        # `open("w")` + dump, which truncated before rendering).
        buf = io.StringIO()
        _YAML.dump(_to_yaml(schema), buf)
        atomic_write_text(self._dir / f"{schema.name}.yml", buf.getvalue())

    # --- mutations --------------------------------------------------------

    def upsert(self, schema: EntityType) -> None:
        """Register or replace ``schema``. Enforces file_pattern + template rules."""
        # Normalize convention fields (statement-primitive) so a directly-constructed
        # schema is stored with the same effective shape as a loaded one. Idempotent.
        schema = apply_conventions(schema)
        self._check_file_pattern_unique(schema)
        self._check_template_exists(schema)
        self._schemas[schema.name] = schema
        self._persist(schema)

    def delete(self, type_: str) -> None:
        require_type(self._schemas, type_)
        del self._schemas[type_]
        target = self._dir / f"{type_}.yml"
        if target.exists():
            target.unlink()

    # --- policy -----------------------------------------------------------

    def _check_file_pattern_unique(self, schema: EntityType) -> None:
        """Two types cannot resolve to the same ``file_pattern`` string."""
        for name, existing in self._schemas.items():
            if name == schema.name:
                continue
            if existing.file_pattern == schema.file_pattern:
                msg = f"file_pattern collision: {schema.name!r} vs existing {name!r} both use {schema.file_pattern!r}"
                raise FilePatternCollisionError(msg)

    def _check_template_exists(self, schema: EntityType) -> None:
        """If ``template`` points at a path, it must exist on disk.

        Templates may be either an absolute path or a path relative to the
        instance config dir. ``None`` means "no template" (legal).
        """
        if not schema.template:
            return
        candidate = Path(schema.template)
        if not candidate.is_absolute():
            candidate = self._dir.parent / "templates" / schema.template
        if not candidate.exists():
            msg = f"template not found for type {schema.name!r}: {candidate}"
            raise TemplateMissingError(msg)


# --- YAML <-> dataclass codec ------------------------------------------------


def _to_yaml(schema: EntityType) -> dict[str, Any]:  # noqa: C901
    # C901 counts thirteen `if present: emit` guards, none of them nested. That is
    # the omit-empty serializer, one guard per optional field; a reader asking how
    # `shape` is written reads one function. A dispatch table would trade that for a
    # transform callable per key and read worse.
    out: dict[str, Any] = {
        "name": schema.name,
        "file_pattern": schema.file_pattern,
    }
    if schema.template is not None:
        out["template"] = schema.template
    if schema.shape is not None:
        out["shape"] = schema.shape
    if schema.projection is not None:
        out["projection"] = {"source_role": schema.projection.source_role}
    # The canonical ``statements`` field is injected from the flag (statement-primitive),
    # never authored — persist only the flag, and omit the injected field from ``fields``
    # so the nested block lives solely in code.
    if schema.supports_statements:
        out["supports_statements"] = True
    authored = [f for f in schema.fields if not (schema.supports_statements and f.name == "statements")]
    if authored:
        out["fields"] = [_field_to_yaml(f) for f in authored]
    if schema.required_relations:
        out["required_relations"] = [_relation_to_yaml(r) for r in schema.required_relations]
    if schema.allowed_relations:
        out["allowed_relations"] = [_relation_to_yaml(r) for r in schema.allowed_relations]
    if schema.on_create_emit:
        out["on_create_emit"] = list(schema.on_create_emit)
    if schema.cardinality_per_instance is not None:
        out["cardinality_per_instance"] = schema.cardinality_per_instance
    if schema.validation_overrides:
        out["validation_overrides"] = dict(schema.validation_overrides)
    if schema.when_to_use:
        out["when_to_use"] = schema.when_to_use
    if schema.default_strength is not None:
        out["default_strength"] = schema.default_strength
    return out


def _field_to_yaml(f: FieldSpec) -> dict[str, Any]:
    """Serialize a FieldSpec, omitting the optional ``enum``/``fields`` when absent."""
    out: dict[str, Any] = {"name": f.name, "type": f.type, "required": f.required}
    if f.enum is not None:
        out["enum"] = list(f.enum)
    if f.fields is not None:
        out["fields"] = [_field_to_yaml(child) for child in f.fields]
    return out


def _relation_to_yaml(r: RelationSpec) -> dict[str, Any]:
    """Serialize a RelationSpec with the OKF wire key ``type`` for the target type.

    The Python field is ``type_`` (``type`` is a builtin), but the persisted
    ontology YAML uses the OKF key ``type`` so an external OKF tool reads it
    directly. ``None`` (the "any type" wildcard) is omitted.
    """
    out: dict[str, Any] = {"name": r.name}
    if r.type_ is not None:
        out["type"] = r.type_
    out["cardinality"] = r.cardinality
    return out


def _relation_from_yaml(raw: dict[str, Any]) -> RelationSpec:
    """Deserialize a relation dict; the OKF ``type`` key maps to ``type_``."""
    data = dict(raw)
    type_ = data.pop("type", None)
    return RelationSpec(name=data["name"], type_=type_, cardinality=data.get("cardinality", "0..n"))


def _field_from_yaml(raw: dict[str, Any]) -> FieldSpec:
    """Deserialize a field dict, coercing ``enum`` to a tuple and recursing into
    nested ``fields`` (object / list[object] sub-fields)."""
    data = dict(raw)
    if data.get("enum") is not None:
        data["enum"] = tuple(data["enum"])
    if data.get("fields") is not None:
        data["fields"] = tuple(_field_from_yaml(child) for child in data["fields"])
    return FieldSpec(**data)


def _projection_from_yaml(raw: object) -> ProjectionSpec | None:
    """Deserialize a ``projection`` block, or ``None`` when absent/malformed.

    A well-formed block is a dict; ``source_role`` defaults to ``"source"`` when
    omitted. A malformed value (non-dict) round-trips to ``None`` (non-projecting)
    — the meta-schema is the gate that surfaces malformed declarations as findings.
    """
    if not isinstance(raw, dict):
        return None
    block = cast("dict[str, Any]", raw)
    source_role = block.get("source_role")
    return ProjectionSpec(source_role=str(source_role) if source_role is not None else "source")


def _from_yaml(raw: dict[str, Any]) -> EntityType:
    schema = EntityType(
        name=raw["name"],
        file_pattern=raw["file_pattern"],
        template=raw.get("template"),
        shape=raw.get("shape"),
        projection=_projection_from_yaml(raw.get("projection")),
        fields=tuple(_field_from_yaml(f) for f in raw.get("fields") or ()),
        required_relations=tuple(_relation_from_yaml(r) for r in raw.get("required_relations") or ()),
        allowed_relations=tuple(_relation_from_yaml(r) for r in raw.get("allowed_relations") or ()),
        on_create_emit=tuple(raw.get("on_create_emit") or ()),
        cardinality_per_instance=raw.get("cardinality_per_instance"),
        validation_overrides=dict(raw.get("validation_overrides") or {}),
        when_to_use=str(raw.get("when_to_use") or ""),
        supports_statements=bool(raw.get("supports_statements", False)),
        default_strength=raw.get("default_strength"),
    )
    # Inject opted-in convention fields (statement-primitive) — single point for
    # both load and register/update (which route through here via _dict_to_schema).
    return apply_conventions(schema)


__all__ = ["OntologyStore", "default_config_root", "ontology_dir_for"]
