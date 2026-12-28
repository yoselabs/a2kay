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

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import (
    Aspect,
    EntityType,
    FieldSpec,
    InlineKind,
    expand_inline_fields,
    field_type_clashes,
    inherit_fields,
    require_type,
)
from a2kay.core.schema.aspects import parse_aspect, with_aspects
from a2kay.core.schema.coerce import str_seq
from a2kay.core.typed_errors import OntologyInvalidError
from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.query_filter import route_problem

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.vault.layout import VaultLayout

_YAML = round_trip_yaml()


def _refuse_field_clashes(schemas: Iterable[EntityType]) -> None:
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


CORE_KINDS: frozenset[str] = frozenset({"ask", "profile"})


def _core_ontology_dir() -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "core" / "ontology"


@functools.cache
def base_fields() -> tuple[FieldSpec, ...]:
    raw = cast("dict[str, list[object]]", _YAML.load((_core_ontology_dir().parent / "base.yml").read_text(encoding="utf-8")))
    return tuple(FieldSpec.model_validate(f) for f in raw.get("fields") or ())


def _route_findings(schemas: dict[str, EntityType]) -> list[str]:
    return [
        f"{name}:route:{route.ask!r}: {problem}"
        for name, schema in schemas.items()
        for route in schema.routes
        if (problem := route_problem(schemas, route))
    ]


@functools.lru_cache(maxsize=1024)
def _parse_kind(stem: str, data: bytes) -> tuple[EntityType | InlineKind | None, tuple[str, ...]]:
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
        reasons.append(f"{name}:unreadable:{exc.error_count()} error(s)")
        return None, tuple(reasons)


class OntologyStore:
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
        return cls(dir_=layout.ontology_dir, vault=layout.vault_root, aspects_dir=layout.aspects_dir, marker=layout.plugin_marker)

    @property
    def schemas(self) -> dict[str, EntityType]:
        return dict(self._schemas)

    @property
    def inline_kinds(self) -> dict[str, InlineKind]:
        return dict(self._inline)

    @property
    def aspects(self) -> dict[str, Aspect]:
        return dict(self._aspects)

    def aspects_for(self, kind: str) -> list[Aspect]:
        return sorted((a for a in self._aspects.values() if a.attaches_to(kind)), key=lambda a: a.name)

    def installed_plugins(self) -> frozenset[str]:
        return self._installed

    @property
    def vault(self) -> Path | None:
        return self._vault

    def get(self, type_: str) -> EntityType:
        return require_type(self._schemas, type_)

    def names(self) -> list[str]:
        return sorted(self._schemas)

    def load(self) -> None:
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
        return list(self._load_findings)

    def _persist(self, schema: EntityType) -> None:
        target = self._dir / f"{schema.name}.yml"
        buf = io.StringIO()
        _YAML.dump(merge_into(self._read_document(target), schema.model_dump(mode="json", by_alias=True)), buf)
        atomic_write_text(target, buf.getvalue())
        WriteScope.touched(str(target))

    def _read_document(self, path: Path) -> object:
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                return _YAML.load(fh)
        except YAMLError:
            return None

    def upsert(self, schema: EntityType) -> None:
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

    def _check_file_pattern_unique(self, schema: EntityType) -> None:
        mine = set(schema.placement.patterns())
        for name, existing in self._schemas.items():
            if name == schema.name:
                continue
            shared = mine & set(existing.placement.patterns())
            if shared:
                msg = f"file_pattern collision: {schema.name!r} vs existing {name!r} both use {min(shared)!r}"
                raise OntologyInvalidError(msg, details={"type": schema.name, "check": "file_pattern_collision"})
