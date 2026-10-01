"""OntologyStore — read/write EntityType YAML files from the vault's ontology dir.

Layout (ADR 0014): ``<vault>/.a2kay/ontology/<type>.yml``, templates beside it in
``<vault>/.a2kay/templates/``; :class:`~a2kay.core.layout.VaultLayout` names both.

The store loads every YAML at startup; ``ValidationService`` and every router read
it live, so a kind registered, changed or reloaded is seen everywhere at once. Writes
go through the store (not direct file IO) so that the in-memory view and the on-disk
view stay aligned.

File_pattern collisions and template existence are checked HERE (the router
delegates), keeping the policy in one place. Per ADR 0012 D2 (hard-enforced
file_pattern), collisions raise; never silently win.
"""

from __future__ import annotations

import functools
import io
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from yaml_merge import merge_into

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, FieldSpec, InlineKind, expand_inline_fields, inherit_fields
from a2kay.core.typed_errors import (
    FilePatternCollisionError,
    TemplateMissingError,
    UnknownTypeError,
)
from a2kay.core.typed_errors import ValidationError as A2KayValidationError
from a2kay.core.write_scope import WriteScope

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout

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
#: vault, overridable, never deletable. A core inline kind would sit in `inline_kinds`,
#: never in `schemas`; there is none since `statement` moved to the kernel pack.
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


def _core_templates_dir() -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "core" / "templates"


class OntologyStore:
    """In-memory schema registry backed by YAML files.

    Construct once per instance; call ``load()`` to populate from disk and
    ``upsert()`` / ``delete()`` to mutate (auto-persists). The store is the
    single writer to the ontology directory.
    """

    def __init__(self, dir_: Path, vault: Path | None = None, templates_dir: Path | None = None) -> None:
        self._dir = dir_
        self._vault = vault
        # The layout keeps templates beside the ontology dir; a test store built on a bare
        # directory gets the same sibling. See `for_layout`.
        self._templates_dir = templates_dir or dir_.parent / "templates"
        self._schemas: dict[str, EntityType] = {}
        self._inline: dict[str, InlineKind] = {}
        self._load_findings: list[str] = []

    @classmethod
    def for_layout(cls, layout: VaultLayout) -> OntologyStore:
        """The vault's ontology, where its layout says it is."""
        return cls(dir_=layout.ontology_dir, vault=layout.vault_root, templates_dir=layout.templates_dir)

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
        base = base_fields()
        for name, schema in list(schemas.items()):
            expanded, missing = expand_inline_fields(schema, inline)
            findings.extend(f"{name}:unknown_inline_kind:{kind}" for kind in missing)
            schemas[name] = inherit_fields(expanded, base)
        self._schemas, self._inline, self._load_findings = schemas, inline, findings

    def _load_file(self, path: Path, schemas: dict[str, EntityType], inline: dict[str, InlineKind], findings: list[str]) -> None:
        # A YAML syntax error used to escape here and take the whole ontology with it —
        # every type in the directory unloadable because one file had a bad indent. It is
        # a finding about that file, like any other.
        raw = self._read_document(path)
        if not isinstance(raw, dict):
            if raw is not None or not path.read_text(encoding="utf-8").strip():
                return
            findings.append(f"{path.stem}:unparsable")
            return
        findings.extend(f"{raw.get('name', path.stem)}:{reason}" for reason in validate_type_definition(raw))
        try:
            if raw.get("storage") == "inline":
                kind = InlineKind.model_validate(raw)
                inline[kind.name] = kind
                return
            schema = EntityType.model_validate(raw)
        except ValidationError as exc:
            # One unreadable file must not take the whole ontology down with it — the same
            # totality the frontmatter readers keep (AGENTS.md §2). It becomes a finding,
            # next to the meta-schema's, and the walk continues.
            findings.append(f"{raw.get('name', path.stem)}:unreadable:{exc.error_count()} error(s)")
            return
        schemas[schema.name] = schema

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
        """Register or replace ``schema``. Enforces file_pattern + template rules."""
        # Expand inline-kind fields so a directly-constructed schema is stored with the
        # same effective shape as a loaded one. A field naming an inline kind that does
        # not exist is refused: the type would validate none of its items.
        schema, missing = expand_inline_fields(schema, self._inline)
        if missing:
            msg = f"unknown_inline_kind: {schema.name} has a field of inline kind {missing[0]!r}, which is not defined"
            raise A2KayValidationError(msg, details={"reason": "unknown_inline_kind", "type": schema.name, "inline_kind": missing[0]})
        schema = inherit_fields(schema, base_fields())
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
            WriteScope.touched(str(target))

    # --- policy -----------------------------------------------------------

    def _check_file_pattern_unique(self, schema: EntityType) -> None:
        """Two types cannot resolve to the same ``file_pattern`` string."""
        for name, existing in self._schemas.items():
            if name == schema.name:
                continue
            if existing.file_pattern == schema.file_pattern:
                msg = f"file_pattern collision: {schema.name!r} vs existing {name!r} both use {schema.file_pattern!r}"
                raise FilePatternCollisionError(msg)

    def template_path(self, schema: EntityType) -> Path | None:
        """Where ``schema``'s template is: the vault's own, else the packaged one of a
        core kind (ADR 0037), else ``None``. An absolute ``template`` is taken as given."""
        if not schema.template:
            return None
        candidate = Path(schema.template)
        if candidate.is_absolute():
            return candidate if candidate.exists() else None
        for directory in (self._templates_dir, _core_templates_dir()):
            if (directory / schema.template).exists():
                return directory / schema.template
        return None

    def _check_template_exists(self, schema: EntityType) -> None:
        """A declared ``template`` must resolve (see :meth:`template_path`). ``None``
        means "no template" (legal)."""
        if schema.template and self.template_path(schema) is None:
            msg = f"template not found for type {schema.name!r}: {self._templates_dir / schema.template}"
            raise TemplateMissingError(msg)
