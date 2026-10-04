"""Fictional name and word pools for the cold vault (AGENTS.md §2: no real data).

Every person here is invented. Company names are the well-known placeholder set
(Acme, Fabrikam, Contoso, ...). The word pool is plain English so codespell stays
quiet, and it deliberately leaves out every word a question searches for:
`continuous`, `integration`, `fabrikam`, `agent`, `skills`, `vault`, `results`,
`r189` — filler text can then never be the answer to an anchor question.
"""

from __future__ import annotations

FIRST_NAMES: tuple[str, ...] = (
    "Alder", "Briar", "Cove", "Dale", "Ember", "Fern", "Garnet", "Hollis",
    "Iris", "Jory", "Kestrel", "Linden", "Marlow", "Nell", "Orrin", "Pell",
    "Quill", "Rowan", "Sorrel", "Thea", "Umber", "Vesper", "Wynn", "Yarrow",
)  # fmt: skip

LAST_NAMES: tuple[str, ...] = (
    "Ashby", "Brindle", "Copperfield", "Dunmore", "Elsworth", "Fallowmere",
    "Gorsefield", "Hartwell", "Inchcombe", "Juniper", "Kettleby", "Larkspur",
    "Mossgrove", "Nettlebed", "Oakhurst", "Pebbleton", "Quarrington", "Rushmere",
)  # fmt: skip

COMPANIES: tuple[str, ...] = (
    "Acme", "Fabrikam", "Contoso", "Zephyr", "Northwind", "Tailspin",
    "Wingtip", "Litware", "Adatum", "Proseware", "Lucerne", "Coho",
)  # fmt: skip

#: Filler vocabulary. Nothing here is a search target of any question or probe.
WORDS: tuple[str, ...] = (
    "budget", "garden", "window", "ledger", "harbor", "lantern", "meadow", "pencil",
    "orchard", "bridge", "kettle", "canvas", "pillow", "timber", "copper", "saddle",
    "marble", "thimble", "beacon", "compass", "parcel", "ribbon", "summit", "tunnel",
    "valley", "willow", "anchor", "basket", "candle", "dinner", "engine", "feather",
    "gravel", "hammer", "island", "jacket", "kitten", "ladder", "magnet", "napkin",
    "oyster", "pepper", "quiver", "rocket", "silver", "teapot", "velvet", "walnut",
    "plan", "review", "draft", "estimate", "schedule", "invoice", "meeting", "outline",
    "sketch", "notes", "followup", "handover", "checklist", "workshop", "proposal", "roadmap",
)  # fmt: skip
