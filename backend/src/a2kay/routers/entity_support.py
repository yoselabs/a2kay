from __future__ import annotations

import contextlib
import hashlib
from typing import TYPE_CHECKING, cast

from lean_wire import is_empty

from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, SecretFileNameError, SensitivityLowerError, VersionConflictError
from a2kay.wire.models import CreateResult, ItemRefusal, WriteResult

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.uri import EntityURI
    from a2kay.routers import _base as verb

SPOKE: tuple[verb.Surface, ...] = ("cli", "api")

ATTACH_ARGUMENTS = {"file_path": "attach.local_file", "name": "attach.name", "media_type": "attach.media_type"}


@contextlib.contextmanager
def attach_arguments() -> Generator[None]:
    try:
        yield
    except (InvalidArgumentError, SecretFileNameError) as exc:
        argument = exc.details.get("argument")
        if isinstance(argument, str) and argument in ATTACH_ARGUMENTS:
            exc.details["argument"] = ATTACH_ARGUMENTS[argument]
        raise


def alias_list(value: object) -> list[str]:
    return [str(a) for a in cast("list[object]", value) if not is_empty(a)] if isinstance(value, list) else []


def ref_text(address: EntityURI | None) -> str | None:
    return None if address is None else address.anchor


def one_ref(ref: str | None, verb_: str) -> str:
    if ref is None:
        msg = f"invalid_argument: {verb_} takes `ref`, or `items`"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    return ref


def require_version(entity: Entity, version: str, *, force: bool) -> None:
    actual = version_of(entity)
    if force or actual == version:
        return
    msg = f"version_conflict: {entity.ref.anchor} is at another version"
    err = VersionConflictError(msg, details={"expected": version, "actual": actual})
    err.current = entity
    raise err


def lowering(ref: str, was: int, now: int) -> SensitivityLowerError:
    names = ("normal", "private", "restricted")
    msg = f"sensitivity_lower: {ref} would go from {names[was]} to {names[now]}"
    return SensitivityLowerError(msg, details={"ref": ref, "from": names[was], "to": names[now]})


def refuse_missing_version(members: object, *others: object) -> None:
    if is_empty(members) or any(o is not None for o in others):
        msg = "invalid_argument: version is required unless the call only adds or removes members"
        raise InvalidArgumentError(msg, hint="read the entity and send its version", details={"argument": "version"})


def sha256_of(body: str | None) -> str:
    return hashlib.sha256((body or "").encode()).hexdigest()


def version_of(entity: Entity) -> str:
    return entity.meta.version if entity.meta is not None else ""


def deduplicated(entity: Entity) -> CreateResult:
    ref = entity.ref.anchor
    return CreateResult(
        ref=ref,
        version=version_of(entity),
        changed=False,
        duplicate_of=ref,
        warnings=[f"deduplicated: an identical entity already exists as {ref}; this is that entity, nothing was written"],
    )


def previewed_create(entity: Entity, warnings: Sequence[str], earlier: frozenset[str]) -> CreateResult:
    kept = [w for w in warnings if not any(f"'{ref}'" in w for ref in earlier)]
    return CreateResult(ref=entity.ref.anchor, version="", changed=True, warnings=kept, validate_only=True)


async def forward(call: Callable[..., Awaitable[object]], args: Mapping[str, object], **extra: object) -> object:
    return await call(**args, **extra)


def previewed_update(address: EntityURI, current: Entity, *, changed: bool, warnings: Sequence[str]) -> WriteResult:
    return WriteResult(ref=address.anchor, version=version_of(current), changed=changed, warnings=list(warnings), validate_only=True)


def refusal(exc: A2KayError, *, details: bool = False) -> ItemRefusal:
    return ItemRefusal(code=exc.code, message=str(exc), hint=exc.hint, details=exc.details or None if details else None)
