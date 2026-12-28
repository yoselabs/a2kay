from __future__ import annotations

import random
import re
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

from ruamel.yaml import YAML

if TYPE_CHECKING:
    from evals.retrieval.corpus import Corpus, Entity

_TEXT = Path(__file__).with_name("longform_text.yml")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
_LONG = (2400, 6000)
_SHORT = (200, 600)
_SHORT_SHARE = {"person": 0.7, "org": 0.7}
_DEFAULT_SHORT_SHARE = 0.1
_OWN_LANGUAGE = 0.8


class _Tables(TypedDict):
    head: list[str]
    items: list[str]
    status: list[str]
    notes: list[str]


class _Language(TypedDict):
    """The padding text of one language (`longform_text.yml`)."""

    headings: list[str]
    people: list[str]
    sentences: list[str]
    tables: _Tables


def _load() -> dict[str, _Language]:
    return cast("dict[str, _Language]", dict(YAML(typ="safe").load(_TEXT.read_text(encoding="utf-8"))))


TEXT = _load()


def lengthen(corpus: Corpus, seed: int) -> None:
    for entity in corpus.entities.values():
        rng = random.Random(f"{seed}:{entity.key}")  # noqa: S311
        entity.body = _lengthen(entity, rng)


def _lengthen(entity: Entity, rng: random.Random) -> str:
    short = rng.random() < _SHORT_SHARE.get(entity.type, _DEFAULT_SHORT_SHARE)
    low, high = _SHORT if short else _LONG
    target = rng.randint(low, high)
    own = "ru" if len(_CYRILLIC.findall(entity.body)) > len(entity.body) * 0.3 else "en"
    head, original = _split_heading(entity.body)
    blocks: list[str] = []
    size = len(original)
    while size < target:
        lang = own if rng.random() < _OWN_LANGUAGE else ("ru" if own == "en" else "en")
        block = _block(TEXT[lang], rng)
        blocks.append(block)
        size += len(block) + 2
    blocks.insert(rng.randint(0, len(blocks)), original.strip())
    return head + "\n\n".join(blocks) + "\n"


def _split_heading(body: str) -> tuple[str, str]:
    if body.startswith("# "):
        first, _, rest = body.partition("\n")
        return first + "\n\n", rest
    return "", body


def _block(lang: _Language, rng: random.Random) -> str:
    roll = rng.random()
    if roll < 0.5:
        body = _paragraph(lang, rng)
    elif roll < 0.75:
        body = "\n".join(f"- {s}" for s in _sentences(lang, rng, rng.randint(4, 6)))
    else:
        body = _table(lang["tables"], lang["people"], rng)
    if rng.random() < 0.4:
        return f"## {rng.choice(lang['headings'])}\n\n{body}"
    return body


def _sentences(lang: _Language, rng: random.Random, count: int) -> list[str]:
    picked = rng.sample(lang["sentences"], count)
    return [s.format(n=rng.randint(2, 40), m=rng.randint(3, 900), person=rng.choice(lang["people"])) for s in picked]


def _paragraph(lang: _Language, rng: random.Random) -> str:
    return " ".join(_sentences(lang, rng, rng.randint(4, 7)))


def _table(spec: _Tables, people: list[str], rng: random.Random) -> str:
    head = spec["head"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for item in rng.sample(spec["items"], rng.randint(4, 7)):
        cells = [item, rng.choice(people), str(rng.randint(1, 120)), rng.choice(spec["status"]), rng.choice(spec["notes"])]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


__all__ = ["TEXT", "lengthen"]
