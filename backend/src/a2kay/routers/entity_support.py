"""What the entity verbs share across their modules: the surfaces, the version of an entity, the refusals every layer raises."""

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

# CLI + internal-spoke surface: off the agent MCP surface, but on the HTTP ``api``
# surface so in-process loopback jobs (ADR-0029) can invoke it over the internal spoke.
SPOKE: tuple[verb.Surface, ...] = ("cli", "api")

#: The wire's `attach` member names, by the argument name the store reports.
ATTACH_ARGUMENTS = {"file_path": "attach.local_file", "name": "attach.name", "media_type": "attach.media_type"}


@contextlib.contextmanager
def attach_arguments() -> Generator[None]:
    """An attach refusal names the wire's ``attach.*`` member, not the store's argument."""
    try:
        yield
    except (InvalidArgumentError, SecretFileNameError) as exc:
        argument = exc.details.get("argument")
        if isinstance(argument, str) and argument in ATTACH_ARGUMENTS:
            exc.details["argument"] = ATTACH_ARGUMENTS[argument]
        raise


def alias_list(value: object) -> list[str]:
    """The aliases a field value holds, as text."""
    return [str(a) for a in cast("list[object]", value) if not is_empty(a)] if isinstance(value, list) else []


def ref_text(address: EntityURI | None) -> str | None:
    return None if address is None else address.anchor


def one_ref(ref: str | None, verb_: str) -> str:
    """The ``ref`` of a call that names one entity; a call with ``items`` has none."""
    if ref is None:
        msg = f"invalid_argument: {verb_} takes `ref`, or `items`"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    return ref


def require_version(entity: Entity, version: str, *, force: bool) -> None:
    """Refuse a write whose ``version`` is not the entity's current one (optimistic-concurrency)."""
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
    """An update without ``version`` may only ``add``/``remove`` members, which commute: nothing to
    add or remove, or any other argument in the call (``others``), needs the read's version."""
    if is_empty(members) or any(o is not None for o in others):
        msg = "invalid_argument: version is required unless the call only adds or removes members"
        raise InvalidArgumentError(msg, hint="read the entity and send its version", details={"argument": "version"})


def sha256_of(body: str | None) -> str:
    """The SHA-256 of a body as stored, the hash a ``body_file`` write returns."""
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
    """What a ``validate_only`` create returns once every check passed: the ref the write would give (a number minted
    now, so two items of a batch may share one) and no version, as nothing is stored. A link to an ``earlier`` item of
    the same batch waits only because that item was not written: the real write would not warn of it (a2kay-sdz9)."""
    kept = [w for w in warnings if not any(f"'{ref}'" in w for ref in earlier)]
    return CreateResult(ref=entity.ref.anchor, version="", changed=True, warnings=kept, validate_only=True)


async def forward(call: Callable[..., Awaitable[object]], args: Mapping[str, object], **extra: object) -> object:
    """Call a verb with the keyword arguments a batch planner validated; the planner's model is what makes them fit."""
    return await call(**args, **extra)


def previewed_update(address: EntityURI, current: Entity, *, changed: bool, warnings: Sequence[str]) -> WriteResult:
    """What a ``validate_only`` update returns once every check passed: the entity's version as it stands, nothing stored."""
    return WriteResult(ref=address.anchor, version=version_of(current), changed=changed, warnings=list(warnings), validate_only=True)


def refusal(exc: A2KayError, *, details: bool = False) -> ItemRefusal:
    """A batch item's refusal: the error a single call would have returned; a create batch leaves out its
    ``details``, an update or delete batch keeps them (ADR 0070), as bounded as the single call's."""
    return ItemRefusal(code=exc.code, message=str(exc), hint=exc.hint, details=exc.details or None if details else None)
