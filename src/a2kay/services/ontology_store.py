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
from importlib.resources import files
from pathlib import Path

from atomic_io import atomic_write_text
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from yaml_merge import merge_into

from a2kay.core.config_home import default_config_root
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, InlineKind, expand_inline_fields
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    TemplateMissingError,
    UnknownTypeError,
)
from a2kay.core.typed_errors import ValidationError as A2KayValidationError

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


#: Kinds the engine itself names (ADR 0037). Packaged with a2kay, registered on every
#: vault, overridable, never deletable. `statement` is an inline kind (ADR 0038): it has
#: no file of its own, so it is in `inline_kinds`, never in `schemas`.
CORE_KINDS: frozenset[str] = frozenset({"profile", "statement"})


def _core_ontology_dir() -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "core" / "ontology"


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
        self._inline: dict[str, InlineKind] = {}
        self._load_findings: list[str] = []

    @classmethod
    def for_instance(cls, instance: str, vault: Path, root: Path | None = None) -> OntologyStore:
        return cls(dir_=ontology_dir_for(instance, root), vault=vault)

    @property
    def schemas(self) -> dict[str, EntityType]:
        return dict(self._schemas)

    @property
    def inline_kinds(self) -> dict[str, InlineKind]:
        """Kinds stored inside their owner's frontmatter (ADR 0038), by name."""
        return dict(self._inline)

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
        or not the vault's pack installed them, and a vault definition of one wins — so a
        vault can move its kernel, but can never be without one.

        Inline kinds load first so every file kind's ``list[<inline kind>]`` field can be
        expanded with the one that wins, whichever directory it came from.
        """
        self._schemas.clear()
        self._inline.clear()
        self._load_findings.clear()
        if self._dir.exists():
            for path in sorted(self._dir.glob("*.yml")):
                self._load_file(path)
        for path in sorted(_core_ontology_dir().glob("*.yml")):
            if path.stem not in self._schemas and path.stem not in self._inline:
                self._load_file(path)
        for name, schema in list(self._schemas.items()):
            expanded, missing = expand_inline_fields(schema, self._inline)
            self._load_findings.extend(f"{name}:unknown_inline_kind:{kind}" for kind in missing)
            self._schemas[name] = expanded

    def _load_file(self, path: Path) -> None:
        # A YAML syntax error used to escape here and take the whole ontology with it —
        # every type in the directory unloadable because one file had a bad indent. It is
        # a finding about that file, like any other.
        raw = self._read_document(path)
        if not isinstance(raw, dict):
            if raw is not None or not path.read_text(encoding="utf-8").strip():
                return
            self._load_findings.append(f"{path.stem}:unparsable")
            return
        for reason in validate_type_definition(raw):
            self._load_findings.append(f"{raw.get('name', path.stem)}:{reason}")
        try:
            if raw.get("storage") == "inline":
                inline = InlineKind.model_validate(raw)
                self._inline[inline.name] = inline
                return
            schema = EntityType.model_validate(raw)
        except ValidationError as exc:
            # One unreadable file must not take the whole ontology down with it — the same
            # totality the frontmatter readers keep (AGENTS.md §2). It becomes a finding,
            # next to the meta-schema's, and the walk continues.
            self._load_findings.append(f"{raw.get('name', path.stem)}:unreadable:{exc.error_count()} error(s)")
            return
        self._schemas[schema.name] = schema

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
        """Register or replace ``schema``. Enforces file_pattern + template rules."""
        # Expand inline-kind fields so a directly-constructed schema is stored with the
        # same effective shape as a loaded one. A field naming an inline kind that does
        # not exist is refused: the type would validate none of its items.
        schema, missing = expand_inline_fields(schema, self._inline)
        if missing:
            msg = f"unknown_inline_kind: {schema.name} has a field of inline kind {missing[0]!r}, which is not defined"
            raise A2KayValidationError(msg, details={"reason": "unknown_inline_kind", "type": schema.name, "inline_kind": missing[0]})
        self._check_file_pattern_unique(schema)
        self._check_template_exists(schema)
        self._schemas[schema.name] = schema
        self._persist(schema)

    def delete(self, type_: str) -> None:
        require_type(self._schemas, type_)
        if type_ in CORE_KINDS:
            msg = f"core_kind: {type_} is a kind a2kay itself depends on; override its definition, never delete it"
            raise A2KayValidationError(msg, details={"reason": "core_kind", "type": type_})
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
