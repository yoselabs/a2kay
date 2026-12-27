"""Everything else the vault holds: sources, inbox, research, lists, asks and experiments."""

from __future__ import annotations

from typing import TYPE_CHECKING

from evals.filing.fixture.data import SOURCES, TARGET, Item, slug, stamp

if TYPE_CHECKING:
    import random


def _sources_inbox(rng: random.Random) -> list[Item]:
    sources: list[Item] = [
        {"type": "source", "title": t, "fields": {"source_type": "web", "date": stamp(rng)}, "body": f"{t}. Saved for reference."}
        for t in SOURCES
    ]
    sources += [
        {"type": "source", "title": f"Vendor note {i}", "fields": {"source_type": "email", "date": stamp(rng)}, "body": "A vendor email."}
        for i in range(1, 7)
    ]
    inbox: list[Item] = [
        {
            "type": "inbox",
            "title": f"Loose thought {i}",
            "fields": {"status": "new", "subtype": "dictation"},
            "body": "A loose dictated line, not triaged.",
        }
        for i in range(1, 11)
    ]
    return sources + inbox


def _research_lists() -> tuple[list[Item], list[Item]]:
    research: list[Item] = [
        {"type": "research", "title": t, "id": slug(t), "fields": {"status": "open", "horizon": "bounded"}, "body": f"## What\n{t}."}
        for t in ("Do clinic phone menus follow a pattern", "Voice model latency over SIP", "State rules on automated calls")
    ]
    lists: list[Item] = [
        {"type": "list", "title": t, "id": slug(t), "parent": f"project/{TARGET}" if i == 0 else f"project/{p}", "body": f"{t}."}
        for i, (t, p) in enumerate(
            (
                ("Test menus to cover", TARGET),
                ("Vendors to compare", "contoso-ghost-listings-poc"),
                ("Legal questions", "acme-billing-audit-poc"),
            )
        )
    ]
    return research, lists


def _list_items(lists: list[Item]) -> list[Item]:
    return [
        {
            "type": "list_item",
            "title": f"{lst['title']} item {n}",
            "parent": f"list/{lst['id']}",
            "body": f"Item {n}.",
            "fields": {"status": "open"},
        }
        for lst in lists
        for n in range(1, 5)
    ]


def _asks() -> list[Item]:
    return [
        {
            "type": "ask",
            "title": f"Which project does note {i} belong to",
            "fields": {"asked_by": "fixture", "options": ["acme", "contoso"]},
        }
        for i in range(1, 6)
    ]


def _experiments() -> list[Item]:
    return [
        {
            "type": "assessment",
            "ref_as": "a1",
            "title": "Reply latency decides menu success",
            "parent": f"project/{TARGET}",
            "fields": {"source_lost": "Fixture: a hunch."},
            "body": "## Assessment\nLatency decides.",
        },
        {
            "type": "assessment",
            "ref_as": "a2",
            "title": "Mapped menus raise the pass rate",
            "parent": f"project/{TARGET}",
            "fields": {"source_lost": "Fixture: a hunch."},
            "body": "## Assessment\nMaps help.",
        },
        {
            "type": "experiment",
            "title": "Replay ten mock menus",
            "parent": f"project/{TARGET}",
            "fields": {"tests": ["$a1"]},
            "body": "## Plan\nReplay.",
        },
        {
            "type": "experiment",
            "title": "Map then press on mock menus",
            "parent": f"project/{TARGET}",
            "fields": {"tests": ["$a2"]},
            "body": "## Plan\nMap then press.",
        },
    ]


def rest(rng: random.Random) -> list[list[Item]]:
    research, lists = _research_lists()
    return [_sources_inbox(rng), research + lists, _list_items(lists) + _asks(), _experiments()]
