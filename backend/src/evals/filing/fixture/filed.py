"""What is filed under the projects: observations, and questions, options, decisions, assessments, docs and journals."""

from __future__ import annotations

from typing import TYPE_CHECKING

from evals.filing.fixture.data import (
    ASSESSMENTS,
    DECISIONS,
    DOCS,
    MONTH_DAYS,
    OPTIONS,
    OWNER,
    PROJECTS,
    QUESTIONS,
    TARGET,
    TOPICS,
    VERBS,
    Item,
    stamp,
)

if TYPE_CHECKING:
    import random


def observations(rng: random.Random, people: list[Item]) -> list[Item]:
    named = [p for p in people if p["id"] != "yulia-bondarenko"]
    items: list[Item] = []
    seen: set[tuple[str, str]] = set()
    # Near-duplicate titles on purpose: the same speaker and topic recur across sibling projects.
    plan = [(p[0], 14 if p[0] == TARGET else 10) for p in PROJECTS[:-1]] + [("acme-phantom-listings-mvp", 14)]
    for proj, count in plan:
        for _ in range(count):
            who, topic = rng.choice(named), rng.choice(TOPICS)
            verb, nature = rng.choice(VERBS)
            title = f"{who['title']} {verb} {topic}"
            if (proj, title) in seen:
                continue
            seen.add((proj, title))
            newest = proj == "acme-phantom-listings-mvp"
            date = stamp(rng, lo=len(MONTH_DAYS) - 5) if newest else stamp(rng)
            items.append(
                {
                    "type": "observation",
                    "title": title,
                    "parent": f"project/{proj}",
                    "fields": {
                        "date": date,
                        "nature": nature,
                        "attributed_to": [f"person/{who['id']}"],
                        "source_lost": "Fixture: filed from memory, no record kept.",
                    },
                    "body": f"## Observed\n{who['title']} {verb} {topic} on {date[:10]}: roughly {rng.randrange(5, 95)} percent of the sample.\n\n## Why it matters\nShapes the plan for {topic}.\n\n## Caveats\nOne source.",
                }
            )
    # Pad to a size where listing by `-when` cannot hold the vault in a screen (the l0 eval's point).
    return items


def children(rng: random.Random) -> list[list[Item]]:
    """Questions, options, decisions, assessments, docs and journals under every project."""
    batch: list[Item] = []
    days = rng.sample(range(1, 29), 20)  # a journal id is its date, unique across parents
    lost: dict[str, object] = {"source_lost": "Fixture: no record kept."}
    for proj in (p[0] for p in PROJECTS):
        parent = f"project/{proj}"
        batch.extend(
            {
                "type": "question",
                "title": f"{t}?",
                "parent": parent,
                "fields": {"kind": "request", **lost},
                "body": f"## Question\n{t}?\n\n## What would settle it\nAn answer.",
            }
            for t in rng.sample(QUESTIONS, 3 if proj == TARGET else 2)
        )
        batch.extend(
            {"type": "option", "title": t, "parent": parent, "fields": lost, "body": f"## What it is\n{t}."}
            for t in rng.sample(OPTIONS, 2 if proj == TARGET else 1)
        )
        batch.extend(
            {
                "type": "decision",
                "title": t,
                "parent": parent,
                "fields": {"decided_by": f"person/{OWNER}", "date": stamp(rng), **lost},
                "body": f"In the context of {proj}, we decided: {t.lower()}.\n\n## Context\nFixture.\n\n## Decision\n{t}.\n\n## Consequences\nNone.",
            }
            for t in rng.sample(DECISIONS, 2)
        )
        batch.extend(
            {
                "type": "assessment",
                "title": t,
                "parent": parent,
                "fields": lost,
                "body": f"## Assessment\n{t}.\n\n## Reasoning\nA guess from a few calls.",
            }
            for t in rng.sample(ASSESSMENTS, 2)
        )
        batch.extend(
            {
                "type": "doc",
                "title": t,
                "parent": parent,
                "fields": {"doc_type": "note", "date": stamp(rng), "status": "working"},
                "body": f"{t} for {proj}.",
            }
            for t in rng.sample(DOCS, 2)
        )
        mine = (days.pop(), days.pop())
        batch.extend(
            {
                "type": "journal",
                "id": f"2026-09-{day:02d}",
                "title": f"Notes {day} September",
                "parent": parent,
                "fields": {"date": f"2026-09-{day:02d}T09:00:00Z"},
                "body": "Short working notes.",
            }
            for day in mine
        )
    return [batch]
