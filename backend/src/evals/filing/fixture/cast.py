"""The cast: persons and the eight conversations that already exist, minutes written."""

from __future__ import annotations

from typing import TYPE_CHECKING

from evals.filing.fixture.data import CAST, CYRILLIC, FIRST, LAST, ORGS, OWNER, TARGET, Item, slug

if TYPE_CHECKING:
    import random


def people(rng: random.Random) -> list[Item]:
    items: list[Item] = [
        {
            "type": "person",
            "title": title,
            "id": pid,
            "fields": {"employer": [f"org/{org}"], **({"aliases": aliases} if aliases else {})},
            "body": note,
        }
        for pid, title, org, aliases, note in CAST
    ]
    seen = {i["id"] for i in items}
    taken = {a for _, _, _, aliases, _ in CAST for a in aliases}
    orgs = [o[0] for o in ORGS]
    while len(items) < 46:
        first, last = rng.choice(FIRST), rng.choice(LAST)
        pid = slug(f"{first} {last}")
        if pid in seen:
            continue
        seen.add(pid)
        aliases = [a for a in (f"{first} {last[0]}.",) if a not in taken]
        if first in CYRILLIC and rng.random() < 0.75:
            aliases.append(f"{CYRILLIC[first]} {last}")
        taken.update(aliases)
        org = rng.choice(orgs)
        items.append(
            {
                "type": "person",
                "title": f"{first} {last}",
                "id": pid,
                "fields": {"employer": [f"org/{org}"], **({"aliases": aliases} if aliases else {})},
                "body": f"Works at {org.title()}.",
            }
        )
    return items


def conversations() -> list[Item]:
    rows = (
        (
            "2026-09-02_14-00-00Z",
            "Kickoff with Acme",
            TARGET,
            ["alex-marlowe", "kim-hartwell", OWNER],
            "Scope: a sample of the directory, one-off. Sponsor wants evidence, not a product.",
        ),
        (
            "2026-09-16_10-30-00Z",
            "Weekly sync, phantom listings PoC",
            TARGET,
            ["jordan-pryce", "roman-zhukovsky", OWNER],
            "PoC 0 limits reviewed; crawler idea raised.",
        ),
        (
            "2026-09-04_16-00-00Z",
            "Contoso ghost listings kickoff",
            "contoso-ghost-listings-poc",
            ["robin-vance", "alex-pryce", "yulia-bondarenko"],
            "Contoso wants continuous monitoring from day one.",
        ),
        (
            "2026-09-11_09-00-00Z",
            "Northwind portal demo",
            "northwind-onboarding-portal",
            ["alexa-dunn", "jordan-kettleby"],
            "Demo of the signup flow; two copy fixes.",
        ),
        ("2026-09-18_13-00-00Z", "Zephyr migration planning", "zephyr-data-lake-migration", ["roman-zhukov"], "Cutover in three waves."),
        (
            "2026-09-23_15-00-00Z",
            "Billing audit status",
            "acme-billing-audit-poc",
            ["kim-hartwell", OWNER],
            "Contracts parsed; invoice matching next.",
        ),
        (
            "2026-09-25_11-00-00Z",
            "Pilot 2025 retrospective",
            "phantom-listings-pilot-2025",
            ["alex-marlowe", OWNER],
            "Forty clinics called by hand; about a third of numbers were dead.",
        ),
        (
            "2026-10-01_17-00-00Z",
            "MVP scoping, first pass",
            "acme-phantom-listings-mvp",
            ["alex-marlowe", "annika-dombrow"],
            "Continuous monitoring is the MVP; no budget yet.",
        ),
    )
    return [
        {
            "type": "conversation",
            "id": cid,
            "title": f"Call {cid[:10]} {cid[11:13]}:{cid[14:16]} · {title}",
            "fields": {
                "medium": "call",
                "channel": "Google Meet",
                "started_at": cid[:10] + "T" + cid[11:13] + ":" + cid[14:16] + ":" + cid[17:19] + "Z",
                "projects": [f"project/{proj}"],
                "people": [f"person/{p}" for p in people],
            },
            "body": f"## Summary\n{summary}\n\n## Decisions & agreements\nNone recorded.\n\n## Action items\nNone.\n\n## Key facts\n{summary}",
        }
        for cid, title, proj, people, summary in rows
    ]
