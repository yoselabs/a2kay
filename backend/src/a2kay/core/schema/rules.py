from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from lean_wire import prune_dict
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

if TYPE_CHECKING:
    from collections.abc import Mapping


from a2kay.core.schema.base import CheckName, Spec

UNKNOWN_THREAD = "unknown"


def is_unknown_thread(value: object) -> bool:
    return isinstance(value, str) and value.strip().casefold() == UNKNOWN_THREAD


WARN_MISSING: dict[str, CheckName] = {"thread": "thread_missing"}


def _said(expected: str | list[str] | bool) -> str:  # noqa: FBT001
    if isinstance(expected, list):
        return " or ".join(expected)
    return str(expected).lower() if isinstance(expected, bool) else expected


class Condition(Spec, BaseModel):
    """What a kind requires while a field has a value (ontology-v2 D9).

    ``when`` maps a field to the value, or values, that switch the rule on; every pair
    must hold. The rest says what is then required: every field in ``require``, at
    least one in ``require_one_of``, a ``## <require_section>`` heading in the body,
    and none of the values in ``disallow``. A field counts as present when it has
    content (required-means-content).

    ``body: optional`` is the one thing a condition relaxes: a kind whose body is
    ``expected`` may leave it empty while the rule holds (a refused option says all it has
    in ``refused_because``). The meta-schema refuses it on a kind that expects no body.
    """

    when: dict[str, str | bool | list[str]]
    require: tuple[str, ...] = ()
    require_one_of: tuple[str, ...] = ()
    require_section: str | None = None
    disallow: dict[str, list[str]] = Field(default_factory=dict)
    body: Literal["optional"] | None = None
    warn: tuple[str, ...] = ()
    hint: str | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written

    def holds(self, values: Mapping[str, object]) -> bool:
        for field, expected in self.when.items():
            options = expected if isinstance(expected, list) else [expected]
            if values.get(field) not in options:
                return False
        return True

    def describe(self) -> str:
        parts = []
        for field, expected in self.when.items():
            shown = _said(expected)
            parts.append(f"{field} is {shown}")
        return " and ".join(parts)

    def state(self) -> str:
        switch = ", ".join(f"{k}: {_said(v)}" for k, v in self.when.items())
        needs = [*self.require, *(["one of " + "/".join(self.require_one_of)] if self.require_one_of else [])]
        return switch + (f" with {' and '.join(needs)}" if needs else "")

    def fields_named(self) -> set[str]:
        return {*self.when, *self.require, *self.require_one_of, *self.disallow, *self.warn}


class ExactlyOne(Spec, BaseModel):
    """Exactly one of ``fields`` has content on every entity of the kind (ADR 0062): a source cited, or
    honestly said to be lost. ``hint`` says how to satisfy it, and is in the refusal.
    """

    fields: tuple[str, ...]
    hint: str = ""

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written


class AnyOf(Spec, BaseModel):
    """At least one of ``fields`` has content on every entity of the kind (ADR 0065): a judgement stands on
    a record, its evidence, or a stated loss. ``hint`` says how to satisfy it, and is in the refusal.
    """

    fields: tuple[str, ...]
    hint: str = ""

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written


class AtMostOne(Spec, BaseModel):
    """No more than one of ``fields`` has content (ADR 0065): a record cited, or its loss stated, not both."""

    fields: tuple[str, ...]

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written


PROVENANCE_FIELDS = ("derived_from", "source_lost")


ANCHOR_HINT = (
    "cite the record it came from in derived_from (a conversation, doc, source, inbox item), or say in source_lost "
    "why none exists; if this does not fit what you file, call feedback naming the rule"
)
