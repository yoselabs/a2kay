from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, cast

from lean_wire import is_empty
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from a2kay.core.typed_errors import A2KayError, InvalidArgumentError
from a2kay.routers.entity_batch import invalid
from a2kay.wire.models import Sensitive

MAX_QUESTIONS = 10


class _Question(BaseModel):
    """One question as the wire sends it: a single ``find``'s arguments."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    text: str | list[str] | None = None
    type_: str | list[str] | None = Field(default=None, alias="type")
    parent: str | None = None
    backlinks_of: str | None = None
    outgoing_of: str | None = None
    edge: str | None = None
    where: dict[str, object] | None = None
    aspect: str | None = None
    order: str | None = None
    counts: list[str] | None = None
    fields: list[str] | None = None
    limit: int | None = None
    cursor: str | None = None
    transitive: bool = True
    sensitive: Sensitive | None = None
    rows: Literal["full", "compact"] | None = None


@dataclass(frozen=True)
class Ask:
    """One question, planned: the arguments of its single ``find``, or the refusal it earned."""

    index: int
    args: dict[str, object] = field(default_factory=dict[str, object])
    refusal: A2KayError | None = None


def plan(queries: Sequence[object], defaults: Mapping[str, object]) -> list[Ask]:
    if not queries or len(queries) > MAX_QUESTIONS:
        msg = f"invalid_argument: queries takes 1 to {MAX_QUESTIONS} questions; send more in further calls"
        raise InvalidArgumentError(msg, details={"argument": "queries", "value": len(queries)})
    for name, why in (
        ("text", "each question carries its own `text` (a list there is one question in several wordings)"),
        ("cursor", "a cursor pages one question; page it with a single find"),
    ):
        if name in defaults:
            msg = f"invalid_argument: {name} beside queries: {why}"
            raise InvalidArgumentError(msg, details={"argument": name})
    try:
        _Question.model_validate(defaults)
    except ValidationError as exc:
        refusal = invalid("", exc, _Question)
        raise refusal from exc
    return [_ask(i, raw, defaults) for i, raw in enumerate(queries)]


def _selects(question: _Question) -> bool:
    chosen = (question.type_, question.parent, question.backlinks_of, question.outgoing_of, question.where)
    return any(not is_empty(value) for value in chosen)


def _ask(index: int, raw: object, shared: Mapping[str, object]) -> Ask:
    if isinstance(raw, str):
        raw = {"text": raw}
    if not isinstance(raw, Mapping):
        msg = f'invalid_argument: queries[{index}] is not text or an object; a question is words, or {{"text": words, ...}}'
        return Ask(index, refusal=InvalidArgumentError(msg))
    try:
        question = _Question.model_validate({**shared, **cast("Mapping[str, object]", raw)})
    except ValidationError as exc:
        return Ask(index, refusal=invalid(f"queries[{index}]", exc, _Question))
    if "text" in question.model_fields_set and (question.text is None or is_empty(question.text)):
        msg = f"invalid_argument: queries[{index}] has no text; a question is words to look for"
        return Ask(index, refusal=InvalidArgumentError(msg, details={"argument": f"queries[{index}].text"}))
    if "text" not in question.model_fields_set and not _selects(question):
        msg = (
            f"invalid_argument: queries[{index}] has no text and no filter; a question is words to look for, "
            f"or a filter to list by (type, parent, backlinks_of, outgoing_of, where); a bare listing is find(type=...)"
        )
        return Ask(index, refusal=InvalidArgumentError(msg, details={"argument": f"queries[{index}].text"}))
    args: dict[str, object] = {name: getattr(question, name) for name in question.model_fields_set}
    if args.get("rows") is None:
        args["rows"] = "compact"
    return Ask(index, args=args)


__all__ = ["MAX_QUESTIONS", "Ask", "plan"]
