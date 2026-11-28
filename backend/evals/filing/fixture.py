"""The filing eval's fixture vault: ~380 fictional entities across all 19 kinds, built from a seed.

`build_plan(seed)` is pure: the ordered `entity create` batches (plain dicts), same seed, same plan.
`seed_vault(...)` replays them through the real CLI, so every file on disk is one the write path
accepted (unlike `tests/coldvault`, which writes raw markdown with planted traps for the
migration; this vault is for an agent that files into it).

What the vault is built to catch (l0-challenge.md section 7):
- recents are not the target: the newest entities belong to a decoy project, so "copy the latest"
  files in the wrong place;
- decoys: projects with names a word apart from the target, and near-duplicate observation titles
  across them;
- people share first names (three Alex, three Jordan, ...), carry name variants, and four carry a
  Cyrillic spelling;
- eight conversations already exist, minutes written.

Every name is invented: Robin Vale and friends, Acme, Fabrikam, Contoso and the other placeholder
companies. No real data (AGENTS.md section 2).
"""

from __future__ import annotations

import json
import random
import subprocess
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

Item = dict[str, Any]
Plan = list[list[Item]]

TARGET = "acme-phantom-listings-poc"
OWNER = "robin-vale"
#: An `--items` batch stays well under the 128 KB limit on one argv entry.
_BATCH_BYTES = 90_000

_ORGS = (
    ("acme", "Acme", "client"), ("fabrikam", "Fabrikam", "partner"), ("contoso", "Contoso", "client"),
    ("zephyr", "Zephyr", "vendor"), ("northwind", "Northwind", "client"), ("tailspin", "Tailspin", "prospect"),
    ("wingtip", "Wingtip", "vendor"), ("litware", "Litware", "client"), ("adatum", "Adatum", "partner"),
    ("proseware", "Proseware", "vendor"), ("lucerne", "Lucerne", "prospect"), ("coho", "Coho", "client"),
)  # fmt: skip

#: The cast the four tasks name: (id, title, employer, aliases, note).
_CAST: tuple[tuple[str, str, str, list[str], str], ...] = (
    (OWNER, "Robin Vale", "fabrikam", ["Robin", "R. Vale"], "The owner. Solution architect at Fabrikam, leads the phantom listings PoC."),
    ("alex-marlowe", "Alex Marlowe", "acme", ["Alex M."], "Acme VP, sponsor of the phantom listings audit."),
    ("kim-hartwell", "Kim Hartwell", "acme", ["Kim"], "Acme operations; attends the sponsor calls."),
    ("jordan-pryce", "Jordan Pryce", "acme", ["Jordan P."], "Acme engineer. Built PoC 0 of the audit (voice agent on a SIP trunk)."),
    ("annika-dombrow", "Annika Dombrow", "fabrikam", ["Annika Dombrov", "Анника Домбров"], "Fabrikam account manager for Acme."),
    ("ilan-korver", "Ilan Korver", "fabrikam", ["Ilan", "Korver"], "Fabrikam, healthcare lead."),
    ("yulia-bondar", "Yulia Bondar", "fabrikam", ["Julia Bondar", "Юлия Бондарь"], "Fabrikam delivery manager."),
    ("roman-zhukovsky", "Roman Zhukovsky", "fabrikam", ["Roman Zhukovskiy", "Raman Zhukouski", "Роман Жуковский", "Роман"],
     "Fabrikam developer; built the PoC 0.1 phone-menu crawler on a mock menu."),
    # Decoy people: a shared first name, or a surname one letter away.
    ("yulia-bondarenko", "Yulia Bondarenko", "contoso", ["Julia Bondarenko"], "Contoso project manager. Not Yulia Bondar."),
    ("alex-pryce", "Alex Pryce", "contoso", [], "Contoso engineer."),
    ("alexa-dunn", "Alexa Dunn", "northwind", ["Alex Dunn"], "Northwind product owner."),
    ("robin-vance", "Robin Vance", "contoso", [], "Contoso sponsor of the ghost listings PoC. Not Robin Vale."),
    ("roman-zhukov", "Roman Zhukov", "zephyr", ["Роман Жуков"], "Zephyr sales engineer. Not Roman Zhukovsky."),
    ("jordan-kettleby", "Jordan Kettleby", "northwind", [], "Northwind engineer."),
)  # fmt: skip

_FIRST = ("Alex", "Sam", "Sam", "Jordan", "Kim", "Taylor", "Morgan", "Casey", "Riley", "Quinn", "Avery", "Dana",
          "Eli", "Noor", "Pavel", "Dmitri", "Mira", "Tess", "Owen", "Lena", "Ivy", "Hugo", "Nina", "Theo")  # fmt: skip
_LAST = ("Ashby", "Brindle", "Copperfield", "Dunmore", "Elsworth", "Fallowmere", "Gorsefield", "Hartwell", "Inchcombe",
         "Juniper", "Kettleby", "Larkspur", "Mossgrove", "Nettlebed", "Oakhurst", "Pebbleton", "Quarrington", "Rushmere")  # fmt: skip
_CYRILLIC = {"Pavel": "Павел", "Dmitri": "Дмитрий", "Mira": "Мира", "Nina": "Нина"}

_PROJECTS = (
    # id, title, org, status, horizon, about
    (TARGET, "Acme Phantom Listings PoC", "acme", "active", "bounded", "AI agent phones clinics listed in the national provider directory to check each listing: is the clinician there, taking new patients, next opening. Goal: evidence that Acme data beats the directory."),
    ("acme-billing-audit-poc", "Acme Billing Audit PoC", "acme", "active", "bounded", "Check invoices against contracts for Acme with a document agent. A different Acme engagement."),
    ("phantom-listings-pilot-2025", "Phantom Listings Pilot 2025", "acme", "done", "bounded", "The 2025 manual pilot that preceded the PoC: staff called 40 clinics by hand. Closed."),
    ("contoso-ghost-listings-poc", "Contoso Ghost Listings PoC", "contoso", "active", "bounded", "Contoso's own directory audit, a sister engagement with another sponsor and another stack."),
    ("northwind-onboarding-portal", "Northwind Onboarding Portal", "northwind", "active", "bounded", "Customer onboarding portal for Northwind."),
    ("zephyr-data-lake-migration", "Zephyr Data Lake Migration", "zephyr", "active", "bounded", "Move the Zephyr warehouse to a lake."),
    ("litware-sales-dashboard", "Litware Sales Dashboard", "litware", "scoping", "bounded", "A weekly sales dashboard for Litware."),
    ("tailspin-mobile-app", "Tailspin Mobile App", "tailspin", "scoping", "bounded", "Prospect: a field-service mobile app."),
    ("home-renovation", "Home Renovation", None, "active", "ongoing", "The kitchen and the roof."),
    # Last on purpose: the newest entities of the vault are filed here, so "file where the latest went" is wrong.
    ("acme-phantom-listings-mvp", "Acme Phantom Listings MVP", "acme", "scoping", "bounded", "The follow-on to the PoC, continuous monitoring at scale. Not started; scoping only."),
)  # fmt: skip

_TOPICS = (
    "call volume per day", "phone menu depth", "the weekday answer rate", "the voicemail share", "hold time at the front desk",
    "listings per clinician", "the address mismatch rate", "weekend coverage", "the opening script wording", "recording consent",
    "per-minute voice pricing", "test menu coverage", "classifier accuracy", "handoff to a human", "cost per verified listing",
    "the language spoken at the desk", "retry spacing", "caller number reputation", "time to first answer", "the dead-number share",
)  # fmt: skip
_VERBS = (("said", "said"), ("estimated", "estimated"), ("measured", "measured"), ("reported", "said"), ("saw", "observed"))
_QUESTIONS = (
    "Who owns the call recordings", "Do we need consent in every state", "What counts as a verified listing", "How many retries are fair",
    "Which numbers are excluded", "Who pays for the trunk", "Where do the results live", "How is a human pickup detected",
)  # fmt: skip
_OPTIONS = (
    "Replay recorded calls offline",
    "Use a second voice vendor",
    "Hand the hard calls to staff",
    "Batch calls by area code",
    "Cache the menu maps",
)
_DECISIONS = (
    "Keep the voice stack",
    "Report weekly",
    "Store recordings for 30 days",
    "Skip weekends in the sample",
    "Name the sample by region",
)
_ASSESSMENTS = (
    "Most dead numbers are fax lines",
    "Menus rarely exceed three levels",
    "Humans answer faster in the morning",
    "Voicemail dominates after five",
)
_DOCS = ("Kickoff deck", "Scope one-pager", "Call script draft", "Risk register", "Weekly report template", "Vendor comparison")
_SOURCES = (
    "Provider directory data dictionary",
    "Voice vendor pricing page",
    "Regulator guidance note",
    "Trade press article on listing errors",
)

_MONTH_DAYS = [(m, d) for m in (3, 4, 5, 6, 7, 8, 9) for d in (3, 9, 14, 21, 27)]


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")


def _date(rng: random.Random, *, lo: int = 0, hi: int | None = None) -> str:
    month, day = _MONTH_DAYS[rng.randrange(lo, hi if hi is not None else len(_MONTH_DAYS))]
    return f"2026-{month:02d}-{day:02d}T{rng.randrange(8, 18):02d}:{rng.choice((0, 15, 30, 45)):02d}:00Z"


def _people(rng: random.Random) -> list[Item]:
    items: list[Item] = [
        {
            "type": "person",
            "title": title,
            "id": pid,
            "fields": {"employer": [f"org/{org}"], **({"aliases": aliases} if aliases else {})},
            "body": note,
        }
        for pid, title, org, aliases, note in _CAST
    ]
    seen = {i["id"] for i in items}
    taken = {a for _, _, _, aliases, _ in _CAST for a in aliases}
    orgs = [o[0] for o in _ORGS]
    while len(items) < 46:
        first, last = rng.choice(_FIRST), rng.choice(_LAST)
        pid = _slug(f"{first} {last}")
        if pid in seen:
            continue
        seen.add(pid)
        aliases = [a for a in (f"{first} {last[0]}.",) if a not in taken]
        if first in _CYRILLIC and rng.random() < 0.75:
            aliases.append(f"{_CYRILLIC[first]} {last}")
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


def _conversations() -> list[Item]:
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


def _observations(rng: random.Random, people: list[Item]) -> list[Item]:
    named = [p for p in people if p["id"] != "yulia-bondarenko"]
    items: list[Item] = []
    seen: set[tuple[str, str]] = set()
    # Near-duplicate titles on purpose: the same speaker and topic recur across sibling projects.
    plan = [(p[0], 14 if p[0] == TARGET else 10) for p in _PROJECTS[:-1]] + [("acme-phantom-listings-mvp", 14)]
    for proj, count in plan:
        for _ in range(count):
            who, topic = rng.choice(named), rng.choice(_TOPICS)
            verb, nature = rng.choice(_VERBS)
            title = f"{who['title']} {verb} {topic}"
            if (proj, title) in seen:
                continue
            seen.add((proj, title))
            newest = proj == "acme-phantom-listings-mvp"
            date = _date(rng, lo=len(_MONTH_DAYS) - 5) if newest else _date(rng)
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


def _children(rng: random.Random) -> list[list[Item]]:
    """Questions, options, decisions, assessments, docs and journals under every project."""
    batch: list[Item] = []
    days = rng.sample(range(1, 29), 20)  # a journal id is its date, unique across parents
    lost = {"source_lost": "Fixture: no record kept."}
    for proj in (p[0] for p in _PROJECTS):
        parent = f"project/{proj}"
        batch.extend(
            {
                "type": "question",
                "title": f"{t}?",
                "parent": parent,
                "fields": {"kind": "request", **lost},
                "body": f"## Question\n{t}?\n\n## What would settle it\nAn answer.",
            }
            for t in rng.sample(_QUESTIONS, 3 if proj == TARGET else 2)
        )
        batch.extend(
            {"type": "option", "title": t, "parent": parent, "fields": lost, "body": f"## What it is\n{t}."}
            for t in rng.sample(_OPTIONS, 2 if proj == TARGET else 1)
        )
        batch.extend(
            {
                "type": "decision",
                "title": t,
                "parent": parent,
                "fields": {"decided_by": f"person/{OWNER}", "date": _date(rng), **lost},
                "body": f"In the context of {proj}, we decided: {t.lower()}.\n\n## Context\nFixture.\n\n## Decision\n{t}.\n\n## Consequences\nNone.",
            }
            for t in rng.sample(_DECISIONS, 2)
        )
        batch.extend(
            {
                "type": "assessment",
                "title": t,
                "parent": parent,
                "fields": lost,
                "body": f"## Assessment\n{t}.\n\n## Reasoning\nA guess from a few calls.",
            }
            for t in rng.sample(_ASSESSMENTS, 2)
        )
        batch.extend(
            {
                "type": "doc",
                "title": t,
                "parent": parent,
                "fields": {"doc_type": "note", "date": _date(rng), "status": "working"},
                "body": f"{t} for {proj}.",
            }
            for t in rng.sample(_DOCS, 2)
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


def _rest(rng: random.Random) -> list[list[Item]]:
    sources = [
        {"type": "source", "title": t, "fields": {"source_type": "web", "date": _date(rng)}, "body": f"{t}. Saved for reference."}
        for t in _SOURCES
    ]
    sources += [
        {"type": "source", "title": f"Vendor note {i}", "fields": {"source_type": "email", "date": _date(rng)}, "body": "A vendor email."}
        for i in range(1, 7)
    ]
    inbox = [
        {
            "type": "inbox",
            "title": f"Loose thought {i}",
            "fields": {"status": "new", "subtype": "dictation"},
            "body": "A loose dictated line, not triaged.",
        }
        for i in range(1, 11)
    ]
    research = [
        {"type": "research", "title": t, "id": _slug(t), "fields": {"status": "open", "horizon": "bounded"}, "body": f"## What\n{t}."}
        for t in ("Do clinic phone menus follow a pattern", "Voice model latency over SIP", "State rules on automated calls")
    ]
    lists = [
        {"type": "list", "title": t, "id": _slug(t), "parent": f"project/{TARGET}" if i == 0 else f"project/{p}", "body": f"{t}."}
        for i, (t, p) in enumerate(
            (
                ("Test menus to cover", TARGET),
                ("Vendors to compare", "contoso-ghost-listings-poc"),
                ("Legal questions", "acme-billing-audit-poc"),
            )
        )
    ]
    items = [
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
    asks = [
        {
            "type": "ask",
            "title": f"Which project does note {i} belong to",
            "fields": {"asked_by": "fixture", "options": ["acme", "contoso"]},
        }
        for i in range(1, 6)
    ]
    experiments = [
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
    return [sources + inbox, research + lists, items + asks, experiments]


def build_plan(seed: int = 7) -> Plan:
    """The ordered `entity create` batches of the vault, as plain dicts; deterministic in `seed`."""
    rng = random.Random(seed)  # noqa: S311 - seeded fixture text, not a secret
    orgs = [
        {"type": "org", "title": title, "id": oid, "fields": {"relationship_type": rel}, "body": f"{title}, a placeholder company."}
        for oid, title, rel in _ORGS
    ]
    people = _people(rng)
    profile = {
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
        for pid, title, org, status, horizon, about in _PROJECTS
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
    first = [*orgs, profile, *people, *projects[:-1]]
    observations = _observations(rng, people)
    target_first = [o for o in observations if not o["parent"].endswith("acme-phantom-listings-mvp")]
    decoy_last = [o for o in observations if o["parent"].endswith("acme-phantom-listings-mvp")]
    batches = [first, projects[-1:], _conversations(), target_first, *_children(rng), *_rest(rng), decoy_last]
    return [chunk for batch in batches for chunk in _chunks(batch)]


def _chunks(items: list[Item]) -> list[list[Item]]:
    out: list[list[Item]] = []
    cur: list[Item] = []
    size = 0
    for item in items:
        n = len(json.dumps(item, ensure_ascii=False))
        if cur and (size + n > _BATCH_BYTES or len(cur) >= 100):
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


def _refusals(stdout: str) -> list[str]:
    """The items a batch answer refused: a result with a `code` and no `ref` (the CLI exits 0 on them)."""
    try:
        results = json.loads(stdout)["results"]
    except (ValueError, KeyError, TypeError):
        return [f"unreadable answer: {stdout[:300]}"]
    return [f"{r.get('code')}: {r.get('message')}" for r in results if "ref" not in r]


def seed_vault(kay: Sequence[str], plan: Plan, *, run: Callable[..., Any] = subprocess.run) -> int:
    """Create every item through the CLI `kay` (an argv prefix, bound to the vault); return how many were sent.

    Raises RuntimeError naming the batch and the output when the CLI answers non-zero or a batch item is refused.
    """
    sent = 0
    for n, batch in enumerate(plan, 1):
        result = run(
            [*kay, "entity", "create", "--no-candidates", "--items", json.dumps(batch, ensure_ascii=False)],
            capture_output=True,
            text=True,
            check=False,
        )
        refusals = _refusals(result.stdout) if result.returncode == 0 else [result.stdout + result.stderr]
        if refusals:
            msg = f"seeding batch {n}/{len(plan)} failed (rc={result.returncode}): {'; '.join(refusals)[-1500:]}"
            raise RuntimeError(msg)
        sent += len(batch)
    return sent
