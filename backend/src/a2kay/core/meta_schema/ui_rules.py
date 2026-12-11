"""What a kind's ``ui`` hints may name: every field exists and has the type the hint needs (ADR 0082)."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.meta_schema.fields import declared_fields

if TYPE_CHECKING:
    from collections.abc import Callable


#: The names a list's `sort` may use besides the kind's own fields: the columns every entity has.
_SORT_COLUMNS = frozenset({"when", "created", "updated", "title", "id"})


def ui_reasons(raw: dict[str, object]) -> list[str]:
    """Every field a ``ui`` hint names is one the kind declares, of the type the hint needs (ADR 0082)."""
    fields: dict[object, dict[str, object]] = {f.get("name"): f for f in declared_fields(raw)}
    reasons = _ui_field_reasons(fields)
    ui = raw.get("ui")
    if not isinstance(ui, dict):
        return reasons
    hints = cast("dict[str, object]", ui)

    def known(where: str, name: object) -> bool:
        if name in fields:
            return True
        reasons.append(f"ui.{where}:{name!r} is not a field of this kind")
        return False

    reasons.extend(_ui_together_reasons(hints.get("together"), known))
    options = hints.get("options")
    if isinstance(options, dict):
        reasons.extend(_ui_options_reasons(cast("dict[str, object]", options), fields, known))
    queue = hints.get("queue")
    if isinstance(queue, dict):
        reasons.extend(_ui_queue_reasons(cast("dict[str, object]", queue), fields, known))
    return reasons


def _ui_field_reasons(fields: dict[object, dict[str, object]]) -> list[str]:
    """A ``duration`` format sits on a number field."""
    return [
        f"fields.{name}.ui:{name!r} is {field.get('type', 'string')!r}, but a duration format needs a number field"
        for name, field in fields.items()
        if isinstance(field.get("ui"), dict) and field["ui"].get("format") == "duration" and field.get("type") not in {"int", "float"}
    ]


def _ui_together_reasons(together: object, known: Callable[[str, object], bool]) -> list[str]:
    """Each field of a ``together`` group is declared by the kind, and in one group only."""
    reasons: list[str] = []
    seen: set[object] = set()
    for group in cast("list[object]", together) if isinstance(together, list) else ():
        for name in cast("list[object]", group) if isinstance(group, list) else ():
            if known("together", name) and name in seen:
                reasons.append(f"ui.together:{name!r} is in two groups — a field is shown once")
            seen.add(name)
    return reasons


def _ui_options_reasons(
    options: dict[str, object], fields: dict[object, dict[str, object]], known: Callable[[str, object], bool]
) -> list[str]:
    """``board`` names an enum field; ``open`` a class of that field (the one a board shows first), so it needs a ``board``;
    ``sort`` a field or a column every entity has."""
    reasons: list[str] = []
    board = options.get("board")
    if board is not None and known("options.board", board):
        field = fields[board]
        if not (field.get("enum") or str(field.get("type", "")).startswith("enum[")):
            reasons.append(f"ui.options.board:{board!r} is not an enum field — a board groups by one")
    opened = options.get("open")
    if opened is not None:
        classes = _classes_of(fields.get(board)) if isinstance(board, str) else None
        if classes is None:
            reasons.append("ui.options.open: needs a board — it names the class of the board's enum field that is open")
        elif opened not in classes:
            reasons.append(f"ui.options.open:{opened!r} is not a class of {board!r} — its classes are {sorted(classes)}")
    sort = options.get("sort")
    if isinstance(sort, str) and sort.removeprefix("-") not in _SORT_COLUMNS:
        known("options.sort", sort.removeprefix("-"))
    return reasons


def _classes_of(field: dict[str, object] | None) -> dict[str, object] | None:
    """The ``classes`` a field declares, or ``None`` when it is not a field or has none to name."""
    held = field.get("classes") if field is not None else None
    return cast("dict[str, object]", held) if isinstance(held, dict) else None


def _ui_queue_reasons(queue: dict[str, object], fields: dict[object, dict[str, object]], known: Callable[[str, object], bool]) -> list[str]:
    """A queue waits by a class (``status`` and ``waiting``) or while a field is empty (``empty``), never both nor neither;
    the fields it names exist, and ``due`` is a datetime."""
    reasons: list[str] = []
    by_class = "status" in queue or "waiting" in queue
    if by_class == ("empty" in queue):
        reasons.append("ui.queue: say either status and waiting, or empty — exactly one way of waiting")
    elif by_class:
        status = queue.get("status")
        if "waiting" not in queue or "status" not in queue:
            reasons.append("ui.queue: status and waiting go together")
        elif known("queue.status", status):
            classes = _classes_of(fields[status]) or {}
            if queue.get("waiting") not in classes:
                reasons.append(f"ui.queue:{queue.get('waiting')!r} is not a class of {status!r} — its classes are {sorted(classes)}")
    else:
        known("queue.empty", queue.get("empty"))
    if "owner" in queue:
        known("queue.owner", queue.get("owner"))
    due = queue.get("due")
    if due is not None and known("queue.due", due) and fields[due].get("type") != "datetime":
        reasons.append(f"ui.queue.due:{due!r} is {fields[due].get('type', 'string')!r}, but a due date must be a datetime field")
    return reasons
