"""Questions a migration asks the owner instead of leaving what it cannot decide (ADR 0084).

A step that lacks the information to apply a change calls ``Inquiry.ask``: with a valid answer in hand it returns it, and
without one it records a ``Question`` and returns ``None``, so the step leaves that one thing as it is. ``a2kay migrate`` prints
the open questions as YAML and exits ``EXIT_QUESTIONS``; an agent asks the owner, writes the ``answer`` of each, and reruns with
``--answers FILE``. A question's id is derived from the data (never a counter), so the same question has the same id on every run.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from typing import TYPE_CHECKING, cast

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

#: The exit code of a run that finished what it could but holds open questions: neither success (0) nor a failure.
EXIT_QUESTIONS = 3
_YAML = YAML()  # round-trip: keeps id, ref, ask in the order written
_YAML.default_flow_style = False


@dataclass(frozen=True)
class Question:
    """One thing a migration could not decide: ``ref`` names the entity, ``ask`` what is ambiguous.

    ``options`` are the allowed answers, verbatim; ``format`` says what a free-text answer looks like when ``options`` are
    not all of it (``None``: only the options are allowed)."""

    id: str
    ref: str
    ask: str
    options: tuple[str, ...] = ()
    format: str | None = None

    def as_dict(self) -> dict[str, object]:
        """The printed shape; ``answer`` is the blank the agent fills."""
        shown: dict[str, object] = {"id": self.id, "ref": self.ref, "ask": self.ask}
        if self.options:
            shown["options"] = list(self.options)
        if self.format:
            shown["format"] = self.format
        shown["answer"] = None
        return shown


class Inquiry:
    """The questions one run collects, and the answers it was given.

    ``active`` is false once the vault is past the format whose step asks, so a finished migration never asks again."""

    def __init__(self, answers: Mapping[str, object] | None = None, *, active: bool = True) -> None:
        self.answers: dict[str, object] = dict(answers or {})
        self.active = active
        self.open: list[Question] = []
        self._used: set[str] = set()

    def ask(self, question: Question, check: Callable[[object], bool] | None = None) -> object | None:
        """The answer to ``question`` when one was given and is allowed, else ``None`` after recording it as open.

        An allowed answer is one of ``options``, or (with a ``format``) one ``check`` accepts. A given but refused answer
        re-opens the question and says so in its text."""
        if question.id in self.answers:
            self._used.add(question.id)
            given = self.answers[question.id]
            if given in question.options or (check is not None and check(given)):
                return given
            question = Question(
                question.id, question.ref, f"answer {given!r} is not allowed. {question.ask}", question.options, question.format
            )
        self.open.append(question)
        return None

    def unused(self) -> list[str]:
        """Answer ids no question of this run took: a typo, or a question that no longer arises."""
        return sorted(set(self.answers) - self._used)

    def render(self) -> str:
        """The open questions as the YAML document ``a2kay migrate`` prints."""
        out = StringIO()
        _YAML.dump({"questions": [q.as_dict() for q in self.open]}, out)
        return out.getvalue()


def load_answers(path: Path) -> dict[str, object]:
    """Read an answers file: a mapping ``{id: answer}``, or the printed ``questions`` list with ``answer`` filled in.

    A blank ``answer`` is no answer. Anything else is refused with a sentence naming the file."""
    try:
        loaded: object = _YAML.load(path.read_text(encoding="utf-8"))
    except (OSError, YAMLError) as exc:
        msg = f"a2kay: cannot read the answers file {path}: {exc}"
        raise SystemExit(msg) from exc
    if isinstance(loaded, dict) and isinstance(loaded.get("questions"), list):
        loaded = cast("dict[str, object]", loaded)["questions"]
    if isinstance(loaded, list):
        entries = cast("list[object]", loaded)
        rows = [cast("dict[str, object]", r) for r in entries if isinstance(r, dict) and "id" in r]
        if len(rows) != len(entries):
            msg = f"a2kay: the answers file {path} holds a list entry with no id"
            raise SystemExit(msg)
        return {str(r["id"]): r["answer"] for r in rows if r.get("answer") not in (None, "")}
    if isinstance(loaded, dict):
        mapping = cast("dict[object, object]", loaded)
        return {str(k): v for k, v in mapping.items() if v not in (None, "")}
    msg = f"a2kay: the answers file {path} must be a mapping of question id to answer, or the printed questions with answers"
    raise SystemExit(msg)
