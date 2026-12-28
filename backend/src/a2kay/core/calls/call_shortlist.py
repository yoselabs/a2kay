"""The shortlist the minutes call picks a call's projects, companies and people from (a2kay-cc0s.7).

Deterministic scoring (``call_evidence``) cannot tell sibling projects of one client apart: the title names the client,
so every project of that client is ``strong``. When two candidates of one kind tie so, the minutes call is also given
the candidates, one context line each, and a small schema. It must pick from the list or say ``none``; anything else
(a ref not on the list, a wrong shape, no answer) is refused, so the call stays pending.

Pure: no store, no model. The job reads the context lines and calls the model.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, NamedTuple, cast

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.calls.call_evidence import Evidence

#: The most candidates one shortlist holds; the best (title hits first) are kept.
SHORTLIST_MAX: Final = 15
#: The line that starts the model's answer, after the minutes.
ANSWER_TAG: Final = "ATTRIBUTION"
_CONTEXT_CHARS = 120


class Entry(NamedTuple):
    """One candidate: its ref, title and one line of context (may be empty)."""

    ref: str
    title: str
    context: str


def is_ambiguous(scored: Sequence[Evidence]) -> bool:
    """Whether two strong candidates of one kind tie, which the scores alone cannot settle."""
    kinds = [e.ref.split("/", 1)[0] for e in scored if e.tier == "strong"]
    return any(kinds.count(kind) > 1 for kind in set(kinds))


def context_line(body: str) -> str:
    """The first line of a body that says something (not a heading), cut short."""
    for line in body.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            return text[:_CONTEXT_CHARS]
    return ""


def ask_block(entries: Sequence[Entry]) -> str:
    """The prompt text that lists the candidates and states the answer's schema."""
    lines = "".join(f"\n- {e.ref}: {e.title}" + (f": {e.context}" if e.context else "") for e in entries[:SHORTLIST_MAX])
    return (
        "\nThe call may be about some of these projects, companies and people (ref: title: context):"
        f"{lines}\n"
        f"After the four sections, add one last line: {ANSWER_TAG} followed by JSON, "
        '{"pick": ["<ref>", ...]} naming only refs from the list above that the call is about, '
        'or {"pick": "none"} when it is about none of them. Never name a ref that is not in the list.\n'
    )


def split_answer(text: str) -> tuple[str, str | None]:
    """The minutes and the raw JSON of the answer line (``None`` when the model gave none)."""
    lines = text.rstrip().splitlines()
    if lines and lines[-1].startswith(ANSWER_TAG):
        return "\n".join(lines[:-1]).rstrip() + "\n", lines[-1][len(ANSWER_TAG) :].strip()
    return text, None


def parse_answer(raw: str | None, allowed: Collection[str]) -> list[str]:
    """The refs the model picked (``[]`` for ``none``); ``ValueError`` when the answer breaks the schema or invents a ref."""
    msg = "attribution answer must be " + '{"pick": ["<ref from the list>", ...]} or {"pick": "none"}'
    if raw is None:
        raise ValueError(msg)
    try:
        data = json.loads(raw)
    except ValueError:
        raise ValueError(msg) from None
    pick = data.get("pick") if isinstance(data, dict) and set(data) == {"pick"} else None
    if pick == "none":
        return []
    if not isinstance(pick, list) or not pick or not all(isinstance(p, str) for p in cast("list[object]", pick)):
        raise ValueError(msg)
    refs = cast("list[str]", pick)
    invented = [p for p in refs if p not in allowed]
    if invented:
        msg = f"attribution answer names refs that are not on the shortlist: {', '.join(invented)}"
        raise ValueError(msg)
    return list(dict.fromkeys(refs))
