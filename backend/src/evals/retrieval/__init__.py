"""The retrieval eval's corpus: a fictional, multilingual vault built for ranking judgments.

`build_eval_vault(root)` writes markdown with plain file writes (as `tests/coldvault`
does) and returns the `Corpus` that `queries.yml` is judged against. Anchors come from
`anchors.yml` and carry a symbolic `key`; filler comes from `filler.py`. Same seed,
byte-identical tree.

Everything is invented (AGENTS.md §2).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from ruamel.yaml import YAML

from evals.retrieval.filler import TOPICS, Filler, FillerEntity
from evals.retrieval.longform import lengthen

_ANCHORS = Path(__file__).with_name("anchors.yml")
_STAMP = "2026-07-15T09:00:00Z"
_LINK = re.compile(r"\{\{([a-z0-9-]+)\}\}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SEED = 11
#: The corpus names: the same entities and judgments, with short or real-length bodies.
LENGTHS = ("short", "long")

#: Filler entities per topic and kind: 10 topics x 26 = 260 entities.
_PER_TOPIC = {"project": 1, "research": 1, "decision": 5, "assessment": 4, "conversation": 4, "journal": 6, "inbox": 5}
_FILLER_PEOPLE = 20


@dataclass
class Entity:
    """One entity file: who it is (`ref`), where, and what it says."""

    key: str
    type: str
    id: str
    path: str
    fields: dict[str, object]
    body: str
    anchor: bool

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    @property
    def title(self) -> str:
        return str(self.fields.get("title") or self.id)

    @property
    def parent(self) -> str | None:
        """The key of the anchor this entity sits under, if any."""
        parent = self.fields.get("_parent")
        return parent if isinstance(parent, str) else None


@dataclass
class Corpus:
    """What the eval vault holds, by key and by ref."""

    entities: dict[str, Entity] = field(default_factory=dict)

    def add(self, entity: Entity) -> None:
        if entity.key in self.entities or any(e.ref == entity.ref for e in self.entities.values()):
            msg = f"retrieval eval: {entity.key} ({entity.ref}) written twice"
            raise ValueError(msg)
        self.entities[entity.key] = entity

    def ref(self, key: str) -> str:
        return self.entities[key].ref

    def by_ref(self) -> dict[str, Entity]:
        return {e.ref: e for e in self.entities.values()}

    @property
    def anchors(self) -> list[Entity]:
        return [e for e in self.entities.values() if e.anchor]

    @property
    def filler(self) -> list[Entity]:
        return [e for e in self.entities.values() if not e.anchor]


def build_eval_vault(root: Path, seed: int = SEED, *, length: str = "short") -> Corpus:
    """Write the eval vault's markdown under `root` and return what it holds.

    ``length`` names the corpus: ``short`` (the recorded baseline's, bodies of a few sentences) or
    ``long`` (the same entities with bodies as long as a real note's; see ``longform.py``).
    """
    if length not in LENGTHS:
        msg = f"retrieval eval: corpus {length!r} is not one of {LENGTHS}"
        raise ValueError(msg)
    corpus = Corpus()
    specs = _load_anchors()
    for spec in specs:
        corpus.add(_anchor(spec, corpus))
    titles = {s["key"]: (f"{s['type']}/{s['id']}", str(s.get("fields", {}).get("title", s["id"]))) for s in specs}
    for entity in corpus.entities.values():
        entity.body = _LINK.sub(lambda m: f"[[{titles[m[1]][0]}|{titles[m[1]][1]}]]", entity.body)
        entity.fields = _link_fields(entity.fields, titles)
    _add_filler(corpus, seed)
    if length == "long":
        lengthen(corpus, seed)
    for entity in corpus.entities.values():
        path = root / entity.path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_frontmatter(entity) + entity.body, encoding="utf-8")
    return corpus


# --- anchors -----------------------------------------------------------------------


class _AnchorSpec(TypedDict):
    """One anchor of `anchors.yml`."""

    key: str
    type: str
    id: str | int  # YAML reads a bare number as an int
    slug: NotRequired[str]
    parent: NotRequired[str]
    body: NotRequired[str]
    fields: NotRequired[dict[str, object]]


def _load_anchors() -> list[_AnchorSpec]:
    data = YAML(typ="safe").load(_ANCHORS.read_text(encoding="utf-8"))
    return [cast("_AnchorSpec", dict(item)) for item in data]


def _anchor(spec: _AnchorSpec, corpus: Corpus) -> Entity:
    fields = dict(spec.get("fields") or {})
    parent_key = spec.get("parent")
    parent_dir = Path(corpus.entities[parent_key].path).parent.as_posix() if parent_key else None
    if parent_key:
        fields["_parent"] = parent_key
    type_, id_ = spec["type"], str(spec["id"])
    path = _place(type_, id_, spec.get("slug") or id_, parent_dir, fields)
    return Entity(spec["key"], type_, id_, path, fields, spec.get("body") or "", anchor=True)


def _link_fields(fields: dict[str, object], titles: dict[str, tuple[str, str]]) -> dict[str, object]:
    return {k: _link_value(v, titles) for k, v in fields.items()}


def _link_value(value: object, titles: dict[str, tuple[str, str]]) -> object:
    if isinstance(value, str):
        return _LINK.sub(lambda m: f"[[{titles[m[1]][0]}]]", value)
    if isinstance(value, list):
        return [_link_value(v, titles) for v in value]
    if isinstance(value, dict):
        return {k: _link_value(v, titles) for k, v in value.items()}
    return value


def _place(type_: str, id_: str, slug: str, parent_dir: str | None, fields: dict[str, object]) -> str:
    when = str(fields.get("started_at") or fields.get("date") or "")
    num = int(id_) if id_.isdigit() else 0
    places = {
        "person": f"People/{num:03d}-{slug}/README.md",
        "org": f"Orgs/{num:03d}-{slug}/README.md",
        "project": f"Projects/{num:03d}-{slug}/README.md",
        "research": f"Researches/{num:03d}-{slug}/readme.md",
        "decision": f"{parent_dir}/decisions/{num:04d}-{slug}.md",
        "assessment": f"{parent_dir}/assessments/{id_}-{slug}.md" if parent_dir else f"Assessments/{id_}-{slug}.md",
        "conversation": f"Conversations/{when[:4]}/{when[5:7]}/{id_}.md",
        "journal": f"Journals/{when[:4]}/{when[5:7]}/{id_}.md",
        "inbox": f"Inbox/{id_}-{slug}.md",
    }
    if type_ not in places:
        msg = f"retrieval eval: no placement for kind {type_!r}"
        raise ValueError(msg)
    return places[type_]


# --- filler ------------------------------------------------------------------------


def _add_filler(corpus: Corpus, seed: int) -> None:
    _FillerPass(corpus, Filler(seed)).run()


class _FillerPass:
    """Places seeded filler beside the anchors: fresh ids, free dates, topic homes."""

    def __init__(self, corpus: Corpus, filler: Filler) -> None:
        self.corpus = corpus
        self.filler = filler
        self.next_id: dict[str, int] = {}
        for e in corpus.entities.values():
            if e.id.isdigit():
                self.next_id[e.type] = max(self.next_id.get(e.type, 0), int(e.id))
        # A filler journal's id is its date: never a date an anchor names, or a date query
        # (`2026-08-14`) would find an unjudged journal of that day.
        self.taken_days = {d for e in corpus.entities.values() for d in _DATE.findall(f"{e.fields} {e.body}")}
        self.homes: dict[int, list[str]] = {}
        self.people: list[str] = []

    def mint(self, type_: str) -> int:
        self.next_id[type_] = self.next_id.get(type_, 0) + 1
        return self.next_id[type_]

    def run(self) -> None:
        for name in self.filler.people[:_FILLER_PEOPLE]:
            pid = str(self.mint("person"))
            path = _place("person", pid, _slug(name), None, {})
            body = f"# {name}\n\nAcquaintance.\n"
            self.corpus.add(Entity(f"filler-person-{pid}", "person", pid, path, {"title": name, "tags": ["contact"]}, body, anchor=False))
            self.people.append(f"person/{pid}")
        items = self.filler.entities(_PER_TOPIC)
        for kind in ("project", "research"):  # containers first, so children can be placed
            for item in (i for i in items if i.type == kind):
                self.container(item)
        for item in items:
            if item.type not in {"project", "research"}:
                self.leaf(item)

    def container(self, item: FillerEntity) -> None:
        kind = item.type
        title = TOPICS[item.topic].project if kind == "project" else item.title
        status = "active" if kind == "project" else "open"
        entity = _filler_entity(item, kind, str(self.mint(kind)), title, None, more={"status": status})
        self.corpus.add(entity)
        self.homes.setdefault(item.topic, []).append(Path(entity.path).parent.as_posix())

    def leaf(self, item: FillerEntity) -> None:
        rng = self.filler.rng
        home = rng.choice(self.homes[item.topic])
        day = item.when or date(2026, 6, 1)
        if item.type == "decision":
            more: dict[str, object] = {"status": "accepted", "date": day.isoformat()}
            entity = _filler_entity(item, "decision", str(self.mint("decision")), item.title, home, more=more)
        elif item.type == "assessment":
            entity = _filler_entity(item, "assessment", str(self.mint("assessment")), item.title, home, more={"status": "open"})
        elif item.type == "conversation":
            hour = rng.randint(8, 18)
            more = {"started_at": f"{day.isoformat()}T{hour:02d}:00:00Z", "participants": [f"[[{r}]]" for r in rng.sample(self.people, 2)]}
            entity = _filler_entity(
                item, "conversation", f"call-{day.isoformat()}-{hour:02d}00-{self.mint('conversation')}", item.title, None, more=more
            )
        elif item.type == "journal":
            while day.isoformat() in self.taken_days:  # step back: never past LAST_DAY
                day = date.fromordinal(day.toordinal() - 1)
            self.taken_days.add(day.isoformat())
            entity = _filler_entity(item, "journal", day.isoformat(), item.title, None, more={"date": day.isoformat()})
        else:
            more = {"status": "new", "arrived_at": f"{day.isoformat()}T09:00:00Z"}
            entity = _filler_entity(item, "inbox", str(self.mint("inbox")), item.title, None, more=more)
        self.corpus.add(entity)


def num_slug(title: str) -> str:
    return _slug(title)[:40].strip("-") or "note"


def _filler_entity(item: FillerEntity, type_: str, id_: str, title: str, home: str | None, *, more: dict[str, object]) -> Entity:
    fields = {"title": title, **more}
    path = _place(type_, id_, num_slug(title), home, fields)
    heading = "" if type_ in {"conversation", "journal", "inbox"} else f"# {title}\n\n"
    return Entity(f"filler-{type_}-{id_}", type_, id_, path, fields, f"{heading}{item.body}\n", anchor=False)


def _slug(text: str) -> str:
    """ASCII-only slug; a Cyrillic title leaves none, and the caller falls back."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# --- writing -----------------------------------------------------------------------


_IDS_IN_FRONTMATTER = {"conversation", "journal", "decision"}


def _frontmatter(entity: Entity) -> str:
    fields = {k: v for k, v in entity.fields.items() if not k.startswith("_")}
    if entity.type in _IDS_IN_FRONTMATTER:
        fields["id"] = entity.id
    fields.update({"type": entity.type, "created": _STAMP, "updated": _STAMP})
    yaml = YAML()
    yaml.default_flow_style = False
    yaml.allow_unicode = True
    yaml.width = 4096
    out = io.StringIO()
    yaml.dump(fields, out)
    return f"---\n{out.getvalue()}---\n"


__all__ = ["LENGTHS", "SEED", "Corpus", "Entity", "build_eval_vault"]
