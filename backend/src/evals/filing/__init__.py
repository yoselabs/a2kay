from __future__ import annotations

from typing import NotRequired, TypedDict


class Seed(TypedDict):
    """The seeded call's fields in the answer key (`answer_key.yml`, `seed:`)."""

    medium: str
    channel: str
    started_at: str
    participants: list[str]
    people: list[str]
    event_title: NotRequired[str]


class Unit(TypedDict):
    """One point worth its own entity, and how the measurement pairs and judges it."""

    id: str
    text: str
    match: list[str]
    kinds: list[str]
    tolerated: NotRequired[list[str]]
    boundary: NotRequired[bool]
    attributed_to: NotRequired[list[str]]


class TaskKey(TypedDict):
    """One task's answer key: its material, the seeded call (None for dictation) and its units."""

    material: str
    conversation: str | None
    speakers: dict[str, str]
    units: list[Unit]
    seeded_title: NotRequired[str]
    seed: NotRequired[Seed]


class AnswerKey(TypedDict):
    """The whole answer key: the project every entity belongs under, the decoys, and a key per task."""

    parent: str
    decoys: list[str]
    tasks: dict[str, TaskKey]
