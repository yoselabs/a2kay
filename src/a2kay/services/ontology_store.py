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
from pathlib import Path, PurePosixPath

from atomic_io import atomic_write_text
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
from yaml_merge import merge_into

from a2kay.core import file_pattern as fp
from a2kay.core.config_home import default_config_root
from a2kay.core.inbox import INBOX_DIR
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, apply_conventions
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


#: The profile kernel's location when no ``profile`` type is registered.
#:
#: The kernel is ADR-0016 identity config that a vault has whether or not its pack
#: declares a ``profile`` kind — the ``kernel`` pack does not. This is the ONE place that
#: spelling exists; seven call sites used to carry their own copy, while the ``k`` pack's
#: own ``profile.yml`` already declared ``file_pattern: Profile/me.md`` and was ignored.
PROFILE_KERNEL_FALLBACK = "Profile/me.md"


def declared_path(schemas: dict[str, EntityType], type_: str, *, id_: str) -> str | None:
    """The vault-relative path an entity of ``type_`` with ``id_`` would occupy.

    ``None`` when the type is not registered — which is a real state, not an error: a
    vault built from the ``kernel`` pack has an identity kernel and no ``profile`` kind.
    Callers pair this with the fallback constant above.

    Asking the ontology is the whole point. The type's ``file_pattern`` is the single
    declaration of where its entities live, and code that spells the path instead is a
    second declaration that cannot be edited by the person who owns the first.
    """
    schema = schemas.get(type_)
    if schema is None:
        return None
    return fp.resolve(schema.file_pattern, {"id": id_, "n": id_, "slug": id_})


def profile_kernel_path(schemas: dict[str, EntityType]) -> str:
    """Where the identity kernel lives — declared if the ``profile`` kind is registered."""
    return declared_path(schemas, "profile", id_="me") or PROFILE_KERNEL_FALLBACK


def inbox_dir_path(schemas: dict[str, EntityType]) -> str:
    """The directory adopted inbox files land in, from ``inbox_file``'s own pattern."""
    declared = declared_path(schemas, "inbox_file", id_="x")
    return str(PurePosixPath(declared).parent) if declared else INBOX_DIR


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
            # A YAML syntax error used to escape here and take the whole ontology
            # with it — every type in the directory unloadable because one file had
            # a bad indent. It is a finding about that file, like any other.
            raw = self._read_document(path)
            if not isinstance(raw, dict):
                if raw is not None or not path.read_text(encoding="utf-8").strip():
                    continue
                self._load_findings.append(f"{path.stem}:unparsable")
                continue
            for reason in validate_type_definition(raw):
                self._load_findings.append(f"{raw.get('name', path.stem)}:{reason}")
            try:
                schema = apply_conventions(EntityType.model_validate(raw))
            except ValidationError as exc:
                # One unreadable file must not take the whole ontology down with it —
                # the same totality the frontmatter readers keep (AGENTS.md §2). It
                # becomes a finding, next to the meta-schema's, and the walk continues.
                self._load_findings.append(f"{raw.get('name', path.stem)}:unreadable:{exc.error_count()} error(s)")
                continue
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
