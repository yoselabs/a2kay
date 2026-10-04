"""Seeded bulk volume for the cold vault: the size and shape that broke the review.

Filler is never the answer to an anchor question: its text comes from `names.WORDS`
(which holds no search target), its calls never list an anchor person, and its ids
avoid every anchor id. Where a question is ABOUT volume (the untriaged inbox), the
answer is computed here from the values written, into a `Manifest` role.

`random.Random(seed)` only, no faker: same seed, byte-identical tree.
"""

from __future__ import annotations

import itertools
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any

from tests.coldvault.manifest import Bare, Entity, Manifest, stamped
from tests.coldvault.names import COMPANIES, FIRST_NAMES, LAST_NAMES, WORDS

#: Anchor ids each kind must leave free.
ANCHOR_PEOPLE = {17, 23}
ANCHOR_PROJECTS = {12, 55, 99}
ANCHOR_RESEARCH = {126, 189}

_START = datetime(2026, 3, 1, 8, 0, tzinfo=UTC)
_SPAN_DAYS = 213  # through 2026-09-30


class Filler:
    """One seeded pass that adds every filler entity to a manifest."""

    def __init__(self, manifest: Manifest, seed: int) -> None:
        self.m = manifest
        self.rng = random.Random(seed)  # noqa: S311 — seeded fixture text, not a secret
        self.project_dirs: list[str] = []
        self.people: list[int] = []

    # --- text ------------------------------------------------------------------

    def words(self, n: int) -> str:
        return " ".join(self.rng.choice(WORDS) for _ in range(n))

    def sentence(self, n: int = 10) -> str:
        return self.words(n).capitalize() + "."

    def title(self) -> str:
        return self.words(3).capitalize()

    def when(self) -> datetime:
        return _START + timedelta(days=self.rng.randrange(_SPAN_DAYS), seconds=self.rng.randrange(36_000))

    def residue(self, fields: dict[str, Any], code: str) -> dict[str, Any]:
        """Leave migration residue (`extra.k_frontmatter`) on about 40% of nodes (Q3)."""
        if self.rng.random() < 0.4:
            fields["extra"] = {"k_frontmatter": {"id": code, "date": self.when().date().isoformat()}}
        return fields

    # --- kinds -----------------------------------------------------------------

    def run(self) -> None:
        self.add_people()
        self.add_companies()
        self.add_projects()
        self.add_research()
        self.add_children()
        self.add_calls()
        self.add_captures()
        self.add_journals()
        self.add_sources()
        self.add_non_entity_files()

    def add_people(self) -> None:
        names = [f"{f} {last}" for f, last in itertools.product(FIRST_NAMES, LAST_NAMES)]
        picked = iter(self.rng.sample(names, 40))
        for pid in range(1, 41):
            name = next(picked)
            if pid in ANCHOR_PEOPLE:
                continue
            slug = name.lower().replace(" ", "-")
            fields = self.residue(stamped("person", name, tags=["contact"]), f"PER{pid:03d}")
            self.m.add(Entity("person", str(pid), f"People/{pid:03d}-{slug}/README.md", fields, f"# {name}\n\n{self.sentence()}\n"))
            self.people.append(pid)

    def add_companies(self) -> None:
        for cid, name in enumerate(COMPANIES, start=1):
            fields = stamped("company", name, website=f"https://{name.lower()}.example")
            self.m.add(
                Entity("company", str(cid), f"Companies/{cid:03d}-{name.lower()}/README.md", fields, f"# {name}\n\n{self.sentence()}\n")
            )

    def add_projects(self) -> None:
        """109 filler projects: with the 3 anchors, 92 `active` of 112 (C5)."""
        ids = [i for i in range(1, 113) if i not in ANCHOR_PROJECTS]
        statuses = ["active"] * 89 + [None] * 10 + ["done"] * 6 + ["paused"] * 4
        self.rng.shuffle(statuses)
        staged = set(self.rng.sample(ids, 3))
        for pid, status in zip(ids, statuses, strict=True):
            title = self.title()
            slug = "-".join(title.lower().split()[:2])
            more: dict[str, Any] = {} if status is None else {"status": status}
            fields = self.residue(stamped("project", title, **more), f"P{pid:03d}")
            stage = "\nStage: delivery\n" if pid in staged else ""
            body = f"# {title}\n\n## What\n\n{self.sentence()}\n{stage}"
            directory = f"Projects/{pid:03d}-{slug}"
            self.m.add(Entity("project", str(pid), f"{directory}/README.md", fields, body))
            self.project_dirs.append(directory)

    def add_research(self) -> None:
        """168 filler research; 12 carry an old R-code that is not their id (C1)."""
        ids = [i for i in range(1, 170) if i not in ANCHOR_RESEARCH]
        renumbered = dict(zip(self.rng.sample(ids, 12), range(201, 213), strict=True))
        for rid in ids:
            title = self.title()
            slug = "-".join(title.lower().split()[:2])
            more: dict[str, Any] = {"status": self.rng.choice(["open", "closed"])}
            heading = f"# {title}"
            if rid in renumbered:
                code = f"R{renumbered[rid]}"
                more["aliases"] = [code]
                heading = f"# {code}: {title}"
            fields = self.residue(stamped("research", title, **more), f"R{rid:03d}")
            body = f"{heading}\n\n## Question\n\n{self.sentence()}\n"
            self.m.add(Entity("research", str(rid), f"Researches/{rid:03d}-{slug}/readme.md", fields, body))

    def add_children(self) -> None:
        """Decisions, claims, signals, registers, items and artifacts under filler projects."""
        for n in range(1, 28):  # 27 decisions + 3 anchors = 30; 20 unquoted dates
            day = self._outside_july()
            when = Bare(day.isoformat()) if n <= 20 else day.isoformat()
            self._child("decision", str(n), f"decisions/{n:04d}-{self._slug()}.md", status="accepted", date=when, id=str(n))
        for n in range(1, 45):  # 44 claims + 6 anchors = 50
            self._child("claim", str(n), f"claims/{n}-{self._slug()}.md", status=self.rng.choice(["open", "supported"]))
        for n in range(1, 38):  # 37 signals + 3 anchors = 40
            sid = f"sig-{self._slug()}-{n}"
            self._child("signal", sid, f"signals/{sid}.md", date=self.when().date().isoformat(), id=sid)
        for n in range(1, 7):  # 6 artifacts + 3 anchors = 9
            aid = f"doc-{self._slug()}-{n}"
            self._child("artifact", aid, f"artifacts/{aid}.md", status="working", id=aid)
        items = iter(range(1, 51))
        for n in range(1, 9):  # 8 registers + 2 sensitive = 10; 50 items + 30 = 80
            rid = f"reg-{self._slug()}-{n}"
            reg_dir = f"{self.rng.choice(self.project_dirs)}/registers/{rid}"
            fields = stamped("register", self.title(), id=rid, item_kind="task")
            self.m.add(Entity("register", rid, f"{reg_dir}/README.md", fields, f"# Register\n\n{self.sentence()}\n"))
            for _ in range(7 if n <= 2 else 6):
                i = next(items)
                fields = stamped("register_item", self.title(), id=str(i), status="open")
                self.m.add(Entity("register_item", str(i), f"{reg_dir}/{i:04d}-item-{i}.md", fields, f"{self.sentence()}\n"))

    def _outside_july(self) -> date:
        while True:
            day = self.when().date()
            if day.month != 7:
                return day

    def _slug(self) -> str:
        return f"{self.rng.choice(WORDS)}-{self.rng.choice(WORDS)}"

    def _child(self, type_: str, id_: str, rel: str, **more: Any) -> None:
        title = self.title()
        fields = self.residue(stamped(type_, title, **more), f"{type_[:3].upper()}{id_}")
        path = f"{self.rng.choice(self.project_dirs)}/{rel}"
        self.m.add(Entity(type_, id_, path, fields, f"# {title}\n\n{self.sentence()}\n"))

    def add_calls(self) -> None:
        """129 filler calls; with the 11 anchors, 140. Never an anchor participant."""
        taken = {e.path for e in self.m.of_type("call")}
        made = 0
        while made < 129:
            at = self.when()
            cid = f"call-{at:%Y-%m-%d-%H%M%S}"
            path = f"Calls/{at:%Y}/{at:%m}/{cid}.md"
            if path in taken:
                continue
            taken.add(path)
            people = self.rng.sample(self.people, self.rng.randint(1, 3))
            fields = stamped(
                "call",
                f"{at:%d} 20_{at:%H} {at:%M} {at:%S}Z",  # the bad migrated titles (C7)
                recorded_at=at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                participants=[f"[[person/{p}]]" for p in people],
            )
            self.m.add(Entity("call", cid, path, self.residue(fields, f"CALL{made}"), f"{self.sentence(16)}\n"))
            made += 1

    def add_captures(self) -> None:
        """60 captures: 41 with `status` omitted (default `new`, W3), 8 `parked`.

        Arrival time is `arrived_at` on 40 and only `extra.k_frontmatter.date` on 20
        (C4). The oldest five untriaged are computed into role `oldest_untriaged`.
        """
        statuses = [None] * 41 + ["parked"] * 8 + ["new"] * 5 + ["triaged"] * 3 + ["dropped"] * 3
        self.rng.shuffle(statuses)
        days = self.rng.sample(range(_SPAN_DAYS), 60)
        arrival_in_extra = set(self.rng.sample(range(1, 61), 20))
        untriaged: list[tuple[date, str]] = []
        for n, (status, offset) in enumerate(zip(statuses, days, strict=True), start=1):
            arrived = (_START + timedelta(days=offset)).date()
            more: dict[str, Any] = {} if status is None else {"status": status}
            if n in arrival_in_extra:
                more["extra"] = {"k_frontmatter": {"date": arrived.isoformat()}}
            else:
                more["arrived_at"] = f"{arrived.isoformat()}T09:00:00Z"
            title = self.title()
            entity = self.m.add(
                Entity("capture", str(n), f"Inbox/{n}-{self._slug()}.md", stamped("capture", title, **more), f"{self.sentence()}\n")
            )
            if status in {None, "new"}:
                untriaged.append((arrived, entity.ref))
        untriaged.sort()
        self.m.roles["untriaged"] = [ref for _, ref in untriaged]
        self.m.roles["oldest_untriaged"] = [ref for _, ref in untriaged[:5]]

    def add_journals(self) -> None:
        """72 journals ending on 2026-09-28; five have no title."""
        first = date(2026, 5, 1)
        offsets = sorted(self.rng.sample(range((date(2026, 9, 28) - first).days), 71))
        days = [first + timedelta(days=o) for o in offsets] + [date(2026, 9, 28)]
        untitled = set(self.rng.sample(range(72), 5))
        for k, day in enumerate(days):
            jid = day.isoformat()
            title = None if k in untitled else f"Journal {jid}"
            fields = stamped("journal", title, date=jid, id=jid)
            self.m.add(Entity("journal", jid, f"Journals/{day:%Y}/{day:%m}/{jid}.md", fields, f"{self.sentence(14)}\n"))

    def add_sources(self) -> None:
        for sid in range(1, 55):  # the sensitive set takes 55..60, the newest
            title = self.title()
            fields = self.residue(stamped("source", title, url=f"https://example.com/doc/{sid}"), f"SRC{sid}")
            self.m.add(Entity("source", str(sid), f"Sources/{sid}-{self._slug()}.md", fields, f"# {title}\n\n{self.sentence()}\n"))

    def add_non_entity_files(self) -> None:
        """Markdown no kind places (S4/C9): indexed by search, never a graph node."""
        for rel in ("backlog.md", "ontology-decisions.md", "notes/scratch.md"):
            self.m.non_entity_files[rel] = f"# Notes\n\n- {self.sentence()}\n- {self.sentence()}\n"
