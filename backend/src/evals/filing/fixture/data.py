"""The fixture's names and facts: who the cast is, what the projects and topics are. All invented."""

from __future__ import annotations

from typing import TYPE_CHECKING, Required, TypedDict

if TYPE_CHECKING:
    import random


class Item(TypedDict, total=False):
    """One `entity create` item of the plan."""

    type: Required[str]
    title: str
    id: str
    parent: str
    ref_as: str
    fields: dict[str, object]
    body: str


Plan = list[list[Item]]

TARGET = "acme-phantom-listings-poc"
OWNER = "robin-vale"
#: An `--items` batch stays well under the 128 KB limit on one argv entry.
BATCH_BYTES = 90_000

ORGS = (
    ("acme", "Acme", "client"), ("fabrikam", "Fabrikam", "partner"), ("contoso", "Contoso", "client"),
    ("zephyr", "Zephyr", "vendor"), ("northwind", "Northwind", "client"), ("tailspin", "Tailspin", "prospect"),
    ("wingtip", "Wingtip", "vendor"), ("litware", "Litware", "client"), ("adatum", "Adatum", "partner"),
    ("proseware", "Proseware", "vendor"), ("lucerne", "Lucerne", "prospect"), ("coho", "Coho", "client"),
)  # fmt: skip

#: The cast the four tasks name: (id, title, employer, aliases, note).
CAST: tuple[tuple[str, str, str, list[str], str], ...] = (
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

FIRST = ("Alex", "Sam", "Sam", "Jordan", "Kim", "Taylor", "Morgan", "Casey", "Riley", "Quinn", "Avery", "Dana",
          "Eli", "Noor", "Pavel", "Dmitri", "Mira", "Tess", "Owen", "Lena", "Ivy", "Hugo", "Nina", "Theo")  # fmt: skip
LAST = ("Ashby", "Brindle", "Copperfield", "Dunmore", "Elsworth", "Fallowmere", "Gorsefield", "Hartwell", "Inchcombe",
         "Juniper", "Kettleby", "Larkspur", "Mossgrove", "Nettlebed", "Oakhurst", "Pebbleton", "Quarrington", "Rushmere")  # fmt: skip
CYRILLIC = {"Pavel": "Павел", "Dmitri": "Дмитрий", "Mira": "Мира", "Nina": "Нина"}

PROJECTS = (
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

TOPICS = (
    "call volume per day", "phone menu depth", "the weekday answer rate", "the voicemail share", "hold time at the front desk",
    "listings per clinician", "the address mismatch rate", "weekend coverage", "the opening script wording", "recording consent",
    "per-minute voice pricing", "test menu coverage", "classifier accuracy", "handoff to a human", "cost per verified listing",
    "the language spoken at the desk", "retry spacing", "caller number reputation", "time to first answer", "the dead-number share",
)  # fmt: skip
VERBS = (("said", "said"), ("estimated", "estimated"), ("measured", "measured"), ("reported", "said"), ("saw", "observed"))
QUESTIONS = (
    "Who owns the call recordings", "Do we need consent in every state", "What counts as a verified listing", "How many retries are fair",
    "Which numbers are excluded", "Who pays for the trunk", "Where do the results live", "How is a human pickup detected",
)  # fmt: skip
OPTIONS = (
    "Replay recorded calls offline",
    "Use a second voice vendor",
    "Hand the hard calls to staff",
    "Batch calls by area code",
    "Cache the menu maps",
)
DECISIONS = (
    "Keep the voice stack",
    "Report weekly",
    "Store recordings for 30 days",
    "Skip weekends in the sample",
    "Name the sample by region",
)
ASSESSMENTS = (
    "Most dead numbers are fax lines",
    "Menus rarely exceed three levels",
    "Humans answer faster in the morning",
    "Voicemail dominates after five",
)
DOCS = ("Kickoff deck", "Scope one-pager", "Call script draft", "Risk register", "Weekly report template", "Vendor comparison")
SOURCES = (
    "Provider directory data dictionary",
    "Voice vendor pricing page",
    "Regulator guidance note",
    "Trade press article on listing errors",
)

MONTH_DAYS = [(m, d) for m in (3, 4, 5, 6, 7, 8, 9) for d in (3, 9, 14, 21, 27)]


def slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")


def stamp(rng: random.Random, *, lo: int = 0, hi: int | None = None) -> str:
    month, day = MONTH_DAYS[rng.randrange(lo, hi if hi is not None else len(MONTH_DAYS))]
    return f"2026-{month:02d}-{day:02d}T{rng.randrange(8, 18):02d}:{rng.choice((0, 15, 30, 45)):02d}:00Z"
