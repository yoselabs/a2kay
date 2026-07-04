"""OntologyStore — read/write KindSchema YAML files from a per-instance config dir.

Layout (per ADR 0011):

    $A2KIT_CONFIG_HOME/a2kay/<instance>/ontology/<kind>.yml

The store loads every YAML at startup and feeds schemas into the
ValidationService. Writes go through the store (not direct file IO) so that
the in-memory view and the on-disk view stay aligned.

File_pattern collisions and template existence are checked HERE (the router
delegates), keeping the policy in one place. Per ADR 0012 D2 (hard-enforced
file_pattern), collisions raise; never silently win.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_kind_definition
from a2kay.core.schema import FieldSpec, KindSchema, RelationSpec
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    NotFoundError,
    TemplateMissingError,
)

_YAML = YAML(typ="rt")
_YAML.preserve_quotes = True
_YAML.indent(mapping=2, sequence=4, offset=2)


def default_config_root() -> Path:
    """Resolve `$A2KIT_CONFIG_HOME` with the standard fallback chain."""
    env = os.environ.get("A2KIT_CONFIG_HOME")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "a2kit"
    return Path.home() / ".config" / "a2kit"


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
        self._schemas: dict[str, KindSchema] = {}
        self._load_findings: list[str] = []

    @classmethod
    def for_instance(cls, instance: str, vault: Path, root: Path | None = None) -> OntologyStore:
        return cls(dir_=ontology_dir_for(instance, root), vault=vault)

    @property
    def schemas(self) -> dict[str, KindSchema]:
        return dict(self._schemas)

    def get(self, kind: str) -> KindSchema:
        if kind not in self._schemas:
            raise NotFoundError(f"kind not registered: {kind}")
        return self._schemas[kind]

    def names(self) -> list[str]:
        return sorted(self._schemas)

    # --- IO ---------------------------------------------------------------

    def load(self) -> None:
        """Populate from `<dir>/*.yml`. Missing dir → empty registry.

        A vault kind that violates the meta-schema is still loaded (best-effort) but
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
            for reason in validate_kind_definition(raw):
                self._load_findings.append(f"{raw.get('name', path.stem)}:{reason}")
            schema = _from_yaml(raw)
            self._schemas[schema.name] = schema

    def load_findings(self) -> list[str]:
        """Meta-schema violations found during the last :meth:`load` (empty when clean)."""
        return list(self._load_findings)

    def _persist(self, schema: KindSchema) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        target = self._dir / f"{schema.name}.yml"
        with target.open("w", encoding="utf-8") as fh:
            _YAML.dump(_to_yaml(schema), fh)

    # --- mutations --------------------------------------------------------

    def upsert(self, schema: KindSchema) -> None:
        """Register or replace ``schema``. Enforces file_pattern + template rules."""
        self._check_file_pattern_unique(schema)
        self._check_template_exists(schema)
        self._schemas[schema.name] = schema
        self._persist(schema)

    def delete(self, kind: str) -> None:
        if kind not in self._schemas:
            raise NotFoundError(f"kind not registered: {kind}")
        del self._schemas[kind]
        target = self._dir / f"{kind}.yml"
        if target.exists():
            target.unlink()

    # --- policy -----------------------------------------------------------

    def _check_file_pattern_unique(self, schema: KindSchema) -> None:
        """Two kinds cannot resolve to the same ``file_pattern`` string."""
        for name, existing in self._schemas.items():
            if name == schema.name:
                continue
            if existing.file_pattern == schema.file_pattern:
                msg = f"file_pattern collision: {schema.name!r} vs existing {name!r} both use {schema.file_pattern!r}"
                raise FilePatternCollisionError(msg)

    def _check_template_exists(self, schema: KindSchema) -> None:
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
            raise TemplateMissingError(f"template not found for kind {schema.name!r}: {candidate}")


# --- YAML <-> dataclass codec ------------------------------------------------


def _to_yaml(schema: KindSchema) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": schema.name,
        "file_pattern": schema.file_pattern,
    }
    if schema.template is not None:
        out["template"] = schema.template
    if schema.shape is not None:
        out["shape"] = schema.shape
    if schema.fields:
        out["fields"] = [_field_to_yaml(f) for f in schema.fields]
    if schema.required_relations:
        out["required_relations"] = [asdict(r) for r in schema.required_relations]
    if schema.allowed_relations:
        out["allowed_relations"] = [asdict(r) for r in schema.allowed_relations]
    if schema.on_create_emit:
        out["on_create_emit"] = list(schema.on_create_emit)
    if schema.allowed_conversions:
        out["allowed_conversions"] = list(schema.allowed_conversions)
    if schema.cardinality_per_instance is not None:
        out["cardinality_per_instance"] = schema.cardinality_per_instance
    if schema.validation_overrides:
        out["validation_overrides"] = dict(schema.validation_overrides)
    if schema.ignore_as_extraction_target:
        out["ignore_as_extraction_target"] = True
    if schema.display_priority:
        out["display_priority"] = list(schema.display_priority)
    return out


def _field_to_yaml(f: FieldSpec) -> dict[str, Any]:
    """Serialize a FieldSpec, omitting optional form metadata when absent."""
    out: dict[str, Any] = {"name": f.name, "type": f.type, "required": f.required}
    if f.description is not None:
        out["description"] = f.description
    if f.widget_hint is not None:
        out["widget_hint"] = f.widget_hint
    if f.enum is not None:
        out["enum"] = list(f.enum)
    if f.aliases:
        out["aliases"] = list(f.aliases)
    return out


def _field_from_yaml(raw: dict[str, Any]) -> FieldSpec:
    """Deserialize a field dict, coercing an ``enum``/``aliases`` list to a tuple."""
    data = dict(raw)
    if data.get("enum") is not None:
        data["enum"] = tuple(data["enum"])
    if data.get("aliases") is not None:
        data["aliases"] = tuple(data["aliases"])
    return FieldSpec(**data)


def _from_yaml(raw: dict[str, Any]) -> KindSchema:
    return KindSchema(
        name=raw["name"],
        file_pattern=raw["file_pattern"],
        template=raw.get("template"),
        shape=raw.get("shape"),
        fields=tuple(_field_from_yaml(f) for f in raw.get("fields") or ()),
        required_relations=tuple(RelationSpec(**r) for r in raw.get("required_relations") or ()),
        allowed_relations=tuple(RelationSpec(**r) for r in raw.get("allowed_relations") or ()),
        on_create_emit=tuple(raw.get("on_create_emit") or ()),
        allowed_conversions=tuple(raw.get("allowed_conversions") or ()),
        cardinality_per_instance=raw.get("cardinality_per_instance"),
        validation_overrides=dict(raw.get("validation_overrides") or {}),
        ignore_as_extraction_target=bool(raw.get("ignore_as_extraction_target") or False),
        display_priority=tuple(raw.get("display_priority") or ()),
    )


__all__ = ["OntologyStore", "default_config_root", "ontology_dir_for"]
