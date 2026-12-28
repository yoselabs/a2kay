from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, ConfigDict

from a2kay.core.entity import SERVER_OWNED, AttachmentEntry, AttachmentProjection, Entity
from a2kay.core.typed_errors import DuplicateValueError, LinkTargetKindError, ServerOwnedKeyError, ValidationFailedError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.validation import ValidationResult


def refuse_blocked(result: ValidationResult) -> list[str]:
    if not result.is_block:
        return write_warnings(result)
    blocking = list(result.errors)
    if blocking and all(f.check == "link_target" and f.facts is not None for f in blocking):
        first = blocking[0]
        msg = f"link_target_kind: {first.reason}"
        raise LinkTargetKindError(msg, details={"field": first.field, **(first.facts or {})})
    findings = [{"check": f.check, "field": f.field, "reason": f.reason, **(f.facts or {})} for f in blocking]
    msg = "validation_failed: " + "; ".join(f"{f.check}:{f.reason}" for f in blocking) if blocking else "validation_failed"
    raise ValidationFailedError(msg, details={"findings": findings})


DOCTOR_ONLY: frozenset[str] = frozenset(
    {
        "type_coerce",
        "schema_drift",
        "shadowed_name",
        "id_written_twice",
        "unplaced_file",
        "type_mismatch",
        "schema_shape_mismatch",
        "thread_missing",
        "excerpt_missing",
    }
)


def write_warnings(result: ValidationResult) -> list[str]:
    return [f"{f.check}: {f.reason}" for f in result.warnings if f.check not in DOCTOR_ONLY]


def refuse_server_owned(keys: Iterable[str]) -> None:
    owned = sorted(set(keys) & SERVER_OWNED)
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, details={"keys": owned})


def refuse_handle(schema: EntityType, keys: Iterable[str]) -> None:
    if schema.handle is not None and "handle" in set(keys):
        msg = f"server_owned_key: ['handle'] is minted per parent by the server, never written as a field of a {schema.name}"
        raise ServerOwnedKeyError(
            msg, hint="leave handle out; it is minted under the parent and re-minted on a move", details={"keys": ["handle"]}
        )


def duplicate_value(schema: EntityType, fields: Mapping[str, object], held: Callable[[str, str], Iterable[str]], ref: EntityURI) -> None:
    for group in schema.unique_keys:
        values = [fields.get(name) for name in group]
        if any(v is None or (isinstance(v, str) and not v.strip()) for v in values):
            continue
        others = set.intersection(*({uri for uri in held(name, str(v)) if uri != str(ref)} for name, v in zip(group, values, strict=True)))
        if others:
            existing = min(others)
            name = " + ".join(group)
            shown = ", ".join(repr(v) for v in values)
            msg = f"duplicate_value: {existing} already has {name} {shown}"
            raise DuplicateValueError(
                msg,
                hint=f"link {existing} instead of creating a second {schema.name}",
                details={"field": name, "existing": existing},
            )


class SaveOutcome(BaseModel):
    """The result of a write, and whether it was one.

    ``changed`` is not decoration. An agent re-sending content it already sent is
    ordinary, and without this flag it is indistinguishable from a real edit: the file is
    rewritten, the indexes re-derived, a ``ChangeEvent`` published, and a job trigger can
    re-fire on its own unchanged output.
    """

    model_config = ConfigDict(frozen=True)

    entity: Entity
    changed: bool
    warnings: list[str] = []


class CreateOutcome(BaseModel):
    """The created entity and every companion the create emitted with it."""

    model_config = ConfigDict(frozen=True)

    entity: Entity
    companions: list[Entity] = []
    warnings: list[str] = []


class MoveOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    entity: Entity


class OverlayOutcome(BaseModel):
    """A derived sibling written beside an entity. ``location`` is transitional, as
    :meth:`EntityStore.locate` is.
    """

    model_config = ConfigDict(frozen=True)

    version: str
    location: str


class AttachmentRef(BaseModel):
    """One located attachment, without its bytes — what a resource_link is built from."""

    model_config = ConfigDict(frozen=True)

    name: str
    media_type: str | None
    uri: str
    filename: str
    size: int


class AttachmentBytes(AttachmentRef):
    """The same, with the bytes. A separate type rather than an optional ``data`` field:
    a caller that asked for bytes always gets them, and one that asked for a link has no
    ``None`` to check. One notion of absence per value (AGENTS.md §2).
    """

    data: bytes


class EntityStore(Protocol):
    def get(self, ref: EntityURI) -> Entity: ...

    def exists(self, ref: EntityURI) -> bool: ...

    def recover_entities(self, type_: str) -> list[Entity]: ...

    def create(
        self,
        type_: str,
        *,
        id_: str | None = None,
        parent: EntityURI | None = None,
        fields: Mapping[str, object] = {},
        body: str | None = None,
        dry_run: bool = False,
    ) -> CreateOutcome: ...

    def save(
        self,
        ref: EntityURI,
        *,
        fields: Mapping[str, object] = {},
        add: Mapping[str, object] = {},
        remove: Mapping[str, object] = {},
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        anchored: Mapping[str, object] = {},
        dry_run: bool = False,
    ) -> SaveOutcome: ...

    def record_projection(
        self, ref: EntityURI, name: str, *, sha256: str | None, projection: AttachmentProjection, text: str | None
    ) -> bool: ...

    def read_projection(self, ref: EntityURI, name: str) -> str: ...

    def record_attachments(self, ref: EntityURI, entries: Sequence[AttachmentEntry]) -> SaveOutcome: ...

    def move(self, ref: EntityURI, *, parent: EntityURI | None, if_version: str | None = None, force: bool = False) -> MoveOutcome: ...

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None: ...

    def write_overlay(self, ref: EntityURI, *, suffix: str, fields: Mapping[str, object] = {}, body: str = "") -> OverlayOutcome: ...

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> AttachmentEntry: ...

    def read_attachment(self, ref: EntityURI, name: str | None, *, limit: int = ...) -> AttachmentBytes: ...

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef: ...

    def locate(self, ref: EntityURI) -> str: ...

    def write(self) -> AbstractAsyncContextManager[None]: ...


__all__ = [
    "AttachmentBytes",
    "AttachmentRef",
    "CreateOutcome",
    "EntityStore",
    "MoveOutcome",
    "OverlayOutcome",
    "SaveOutcome",
    "refuse_server_owned",
]
