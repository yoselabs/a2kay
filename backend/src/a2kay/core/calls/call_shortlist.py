from __future__ import annotations

import json
from typing import TYPE_CHECKING, Final, NamedTuple, cast

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.calls.call_evidence import Evidence

SHORTLIST_MAX: Final = 15
ANSWER_TAG: Final = "ATTRIBUTION"
_CONTEXT_CHARS = 120


class Entry(NamedTuple):
    ref: str
    title: str
    context: str


def is_ambiguous(scored: Sequence[Evidence]) -> bool:
    kinds = [e.ref.split("/", 1)[0] for e in scored if e.tier == "strong"]
    return any(kinds.count(kind) > 1 for kind in set(kinds))


def context_line(body: str) -> str:
    for line in body.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            return text[:_CONTEXT_CHARS]
    return ""


def ask_block(entries: Sequence[Entry]) -> str:
    lines = "".join(f"\n- {e.ref}: {e.title}" + (f": {e.context}" if e.context else "") for e in entries[:SHORTLIST_MAX])
    return (
        "\nThe call may be about some of these projects, companies and people (ref: title: context):"
        f"{lines}\n"
        f"After the four sections, add one last line: {ANSWER_TAG} followed by JSON, "
        '{"pick": ["<ref>", ...]} naming only refs from the list above that the call is about, '
        'or {"pick": "none"} when it is about none of them. Never name a ref that is not in the list.\n'
    )


def split_answer(text: str) -> tuple[str, str | None]:
    lines = text.rstrip().splitlines()
    if lines and lines[-1].startswith(ANSWER_TAG):
        return "\n".join(lines[:-1]).rstrip() + "\n", lines[-1][len(ANSWER_TAG) :].strip()
    return text, None


def parse_answer(raw: str | None, allowed: Collection[str]) -> list[str]:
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
