from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import TypedDict, cast

from ruamel.yaml import YAML

_VOCABULARY = Path(__file__).with_name("filler_topics.yml")
_START = date(2026, 3, 1)
LAST_DAY = date(2026, 9, 19)
_SPAN_DAYS = (LAST_DAY - _START).days + 1


@dataclass(frozen=True)
class Topic:
    """One filler subject: titles and sentences to draw from, in one language."""

    lang: str
    project: str
    titles: tuple[str, ...]
    sentences: tuple[str, ...]


class _TopicRow(TypedDict):
    lang: str
    project: str
    titles: list[str]
    sentences: list[str]


class _Vocabulary(TypedDict):
    """`filler_topics.yml`."""

    reserved: list[str]
    first_names: list[str]
    last_names: list[str]
    topics: list[_TopicRow]


def _load() -> _Vocabulary:
    return cast("_Vocabulary", dict(YAML(typ="safe").load(_VOCABULARY.read_text(encoding="utf-8"))))


_DATA = _load()
RESERVED: tuple[str, ...] = tuple(_DATA["reserved"])
FIRST_NAMES: tuple[str, ...] = tuple(_DATA["first_names"])
LAST_NAMES: tuple[str, ...] = tuple(_DATA["last_names"])
TOPICS: tuple[Topic, ...] = tuple(Topic(t["lang"], t["project"], tuple(t["titles"]), tuple(t["sentences"])) for t in _DATA["topics"])


@dataclass
class FillerEntity:
    """One filler entity before placement: kind, title, body, optional date and topic."""

    type: str
    title: str
    body: str
    topic: int
    when: date | None = None


class Filler:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)  # noqa: S311
        names = [f"{f} {last}" for f in FIRST_NAMES for last in LAST_NAMES]
        self.people = self.rng.sample(names, 24)

    def _fill(self, text: str) -> str:
        return text.format(n=self.rng.randint(2, 40), m=self.rng.randint(3, 900), person=self.rng.choice(self.people))

    def body(self, topic: Topic, k: int) -> str:
        picked = self.rng.sample(topic.sentences, min(k, len(topic.sentences)))
        return " ".join(self._fill(s) for s in picked)

    def title(self, topic: Topic) -> str:
        return self._fill(self.rng.choice(topic.titles))

    def day(self) -> date:
        return _START + timedelta(days=self.rng.randrange(_SPAN_DAYS))

    def entities(self, per_topic: dict[str, int]) -> list[FillerEntity]:
        out: list[FillerEntity] = []
        for t_index, topic in enumerate(TOPICS):
            for kind, count in per_topic.items():
                for _ in range(count):
                    title = self.title(topic)
                    k = self.rng.randint(2, 4)
                    out.append(FillerEntity(kind, title, self.body(topic, k), t_index, self.day()))
        return out


__all__ = ["LAST_DAY", "RESERVED", "TOPICS", "Filler", "FillerEntity", "Topic"]
