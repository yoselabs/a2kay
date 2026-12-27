"""The ordered `entity create` batches of the vault, deterministic in the seed."""

from __future__ import annotations

import json
import random

from evals.filing.fixture.cast import conversations
from evals.filing.fixture.cast import people as make_people
from evals.filing.fixture.data import BATCH_BYTES, ORGS, OWNER, PROJECTS, Item, Plan
from evals.filing.fixture.filed import children
from evals.filing.fixture.filed import observations as make_observations
from evals.filing.fixture.rest import rest


def build_plan(seed: int = 7) -> Plan:
    """The ordered `entity create` batches of the vault, as plain dicts; deterministic in `seed`."""
    rng = random.Random(seed)  # noqa: S311 - seeded fixture text, not a secret
    orgs: list[Item] = [
        {"type": "org", "title": title, "id": oid, "fields": {"relationship_type": rel}, "body": f"{title}, a placeholder company."}
        for oid, title, rel in ORGS
    ]
    people = make_people(rng)
    profile: Item = {
        "type": "profile",
        "title": "Robin Vale",
        "id": "me",
        "fields": {"role": "Solution architect", "employer": ["org/fabrikam"]},
        "body": "Solution architect at Fabrikam.",
    }
    projects: list[Item] = [
        {
            "type": "project",
            "title": title,
            "id": pid,
            "fields": {
                "status": status,
                "horizon": horizon,
                "aliases": [title.replace("PoC", "proof of concept")],
                **({"about": [f"org/{org}"]} if org else {}),
            },
            "body": about,
        }
        for pid, title, org, status, horizon, about in PROJECTS
    ]
    # The target's stakeholders; the MVP decoy is created last so its children are the newest.
    projects[0]["fields"]["stakeholders"] = [
        {"person": f"person/{p}", "role": r}
        for p, r in (
            ("alex-marlowe", "sponsor"),
            ("jordan-pryce", "built PoC 0"),
            ("roman-zhukovsky", "developer"),
            ("annika-dombrow", "account manager"),
            (OWNER, "lead"),
        )
    ]
    first: list[Item] = [*orgs, profile, *people, *projects[:-1]]
    observations = make_observations(rng, people)
    target_first = [o for o in observations if not o["parent"].endswith("acme-phantom-listings-mvp")]
    decoy_last = [o for o in observations if o["parent"].endswith("acme-phantom-listings-mvp")]
    batches: list[list[Item]] = [first, projects[-1:], conversations(), target_first, *children(rng), *rest(rng), decoy_last]
    return [chunk for batch in batches for chunk in chunks(batch)]


def chunks(items: list[Item]) -> list[list[Item]]:
    out: list[list[Item]] = []
    cur: list[Item] = []
    size = 0
    for item in items:
        n = len(json.dumps(item, ensure_ascii=False))
        if cur and (size + n > BATCH_BYTES or len(cur) >= 100):
            out.append(cur)
            cur, size = list[Item](), 0
        cur.append(item)
        size += n
    if cur:
        out.append(cur)
    return out


def entity_count(plan: Plan) -> int:
    return sum(len(b) for b in plan)


def kinds_in(plan: Plan) -> set[str]:
    return {i["type"] for b in plan for i in b}
