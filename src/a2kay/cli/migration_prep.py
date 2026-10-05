"""Manifest skeletons for source files nothing in the vault came from (k-delta-migration D5).

Deterministic: a default kind and parent per place in the source corpus, the source's own
frontmatter split into what the kind declares and what it does not (kept under
``extra.k_frontmatter``, so nothing is lost and nothing undeclared is written). The
entries are what an AI pass then edits — kinds per ADR 0043, claims out of
``claims.yaml`` — before ``validate`` and ``write``. Nothing here touches the vault.

In ``cli`` beside the writer, not ``services``: the source corpus is markdown that is not
the vault's, and the file-format contract gives vault file I/O one owner.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from any_markdown import Markdown
from ruamel.yaml import YAML

from a2kay.core.entity import parse_timestamp
from a2kay.core.slug import slugify
from a2kay.services.files import documents
from a2kay.services.migration.manifest import Entry, ManifestHeader, deferred_link, source_hash

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

    from any_markdown import WikiLink

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.services.migration.manifest import Manifest
    from a2kay.services.migration.source_scope import SourceScope

_PREFIX = re.compile(r"^[A-Za-z]?\d+[a-z]?-")  # `012-`, `146c-`, and inbox `I0001-`
_yaml = YAML(typ="safe")
_HEADING = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class PrepReport:
    written: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)
    #: Files whose frontmatter did not parse: written with it left in the body.
    unparsed: list[str] = field(default_factory=list)
    #: Files whose frontmatter parsed only after quoting a top-level value holding ``: ``.
    repaired: list[str] = field(default_factory=list)
    #: ``<source file> → artifact: <kind> needs <field>`` for a file whose source lacks a
    #: field its kind requires, filed as an artifact instead of given a made-up value.
    fallback: list[str] = field(default_factory=list)
    links_rewritten: int = 0
    links_deferred: int = 0
    links_as_text: int = 0


class _Links:
    """Body links rewritten for the vault: a source link names a source folder or file.

    One that names a linked source (an entity's ``k_source``) points at that entity; one
    already in the vault's own ``type/id`` form stays; any other would be a broken link,
    which the write gate refuses, so it becomes code text — kept, not a link. Links inside
    code spans and fences are left alone (``any_markdown`` scans as the indexer does).
    """

    def __init__(
        self,
        source_links: Mapping[str, str],
        taken: Mapping[str, set[str]],
        siblings: Iterable[str] = (),
        aliases: Mapping[str, str] | None = None,
    ) -> None:
        self._taken = taken
        self._keys = _keyed(source_links.items())
        self._siblings = _keyed((s, s) for s in siblings)
        # Extra names a sibling answers to, e.g. `T3` for the third section of a file.
        for name, source in (aliases or {}).items():
            self._siblings[name.lower()] = source
        self.rewritten = 0
        self.deferred = 0
        self.as_text = 0

    @staticmethod
    def _lookup(keys: Mapping[str, str | None], anchor: str) -> str | None:
        text = anchor.strip().removesuffix(".md").rstrip("/")
        last = text.rsplit("/", 1)[-1]
        for key in (text.lower(), last.lower(), _PREFIX.sub("", last).lower()):
            if keys.get(key):
                return keys[key]
        return None

    def _target(self, anchor: str) -> str | None:
        return self._lookup(self._keys, anchor)

    def _in_vault(self, anchor: str) -> bool:
        type_, _, id_ = anchor.strip().partition("/")
        return id_ in self._taken.get(type_, set())

    def rewrite(self, body: str) -> str:
        def repl(link: WikiLink) -> str:
            if self._in_vault(link.anchor):
                return link.text
            target = self._target(link.anchor)
            if target is not None:
                self.rewritten += 1
                return f"[[{target}|{link.name or link.anchor}]]"
            sibling = self._lookup(self._siblings, link.anchor)
            if sibling is not None:
                self.deferred += 1
                return deferred_link(sibling, link.name or link.anchor)
            self.as_text += 1
            return f"`{link.text}`"

        return Markdown(body).replace_wikilinks(repl).text


_DATED = re.compile(r"^\d{4}-\d{2}-\d{2}")
_LEADING_ID = re.compile(r"^([A-Za-z]?\d+[a-z]?)-")


def _keyed(pairs: Iterable[tuple[str, str]]) -> dict[str, str | None]:
    """Every name a source path answers to as a link: the path, its last segment, that
    segment without its number, and the number alone (``[[I0219]]``). A key two sources
    answer to names neither."""
    keys: dict[str, str | None] = {}
    for source, target in pairs:
        last = source.rstrip("/").rsplit("/", 1)[-1].removesuffix(".md")
        names = {source.lower().removesuffix(".md"), last.lower(), _PREFIX.sub("", last).lower()}
        leading = _LEADING_ID.match(last)
        if leading:
            names.add(leading.group(1).lower())
        for key in names - {""}:
            keys[key] = target if keys.get(key, target) == target else None
    return keys


@dataclass(frozen=True)
class _Place:
    kind: str
    parent_source: str | None = None
    slug: str = ""
    #: An explicit id, for a kind named by a date (`call`, `journal`) rather than a slug.
    id_: str = ""
    #: The id lacks the leading date its kind is placed by; prep finds one or skips it.
    needs_date: bool = False


#: Kinds whose file path is built from a date-led id (`Calls/{yyyy}/{mm}/…`).
_DATE_PLACED = frozenset({"call", "journal"})
#: What the placement reads `{yyyy}/{mm}` from: a leading date not followed by `-` or a digit.
_DATE_ID = re.compile(r"^\d{4}-\d{2}-\d{2}(?![0-9-])")
_ANY_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _date_for(rel: str, frontmatter: Mapping[str, Any]) -> str | None:
    """A date for a call or journal whose name does not start with one: its day folder,
    then ``recorded_at`` or ``date``, then a date anywhere in its name."""
    for folder in reversed(rel.split("/")[:-1]):
        if _DATED.fullmatch(folder):
            return folder
    for key in ("recorded_at", "date"):
        found = _ANY_DATE.search(str(frontmatter.get(key) or ""))
        if found:
            return found.group(1)
    found = _ANY_DATE.search(rel.rsplit("/", 1)[-1])
    return found.group(1) if found else None


def _readme(folder: str, scope: SourceScope) -> str | None:
    """The folder's readme as its name is spelled on disk.

    Listed, not probed: on a case-insensitive disk ``readme.md`` "exists" beside a
    ``README.md``, and a parent named in the wrong case names no entry.
    """
    directory = scope.root / folder
    if not directory.is_dir():
        return None
    return next((f"{folder}/{p.name}" for p in sorted(directory.iterdir()) if p.name.lower() == "readme.md"), None)


#: What prep takes as a document by default; plain text and subtitles only when asked.
_DOCUMENTS = (".md", ".pdf")
_TEXT_DOCUMENTS = (*_DOCUMENTS, ".txt", ".vtt")


def _folder_place(parts: list[str], scope: SourceScope, kind: str, documents: tuple[str, ...] = _DOCUMENTS) -> _Place | None:
    """A file in a research or project folder: its readme (the folder's entity), a
    research's claim ledger, or one of its documents."""
    folder = "/".join(parts[:2])
    bare_folder = _PREFIX.sub("", parts[1])
    if len(parts) == 3 and parts[2].lower() == "readme.md":
        return _Place(kind, slug=slugify(bare_folder, fallback=""))
    parent = _readme(folder, scope)
    if parent is None:
        return None
    if len(parts) == 3 and parts[2] == "claims.yaml" and kind == "research":
        return _Place("claim", parent_source=parent)
    if not parts[-1].lower().endswith(documents):
        return None
    # Folder first, so two `analysis.md` of two researches differ; cut short enough
    # that the file's own part survives the 48-character slug.
    inner = "/".join(parts[2:]).rsplit(".", 1)[0]
    return _Place("artifact", parent_source=parent, slug=f"{slugify(bare_folder, max_length=16)}-{slugify(inner, max_length=31)}")


#: Files at the top of a held folder that are not knowledge: agent config, the derived
#: index. Deeper down the same names are documents: a stage's ``_index.md`` is its brief,
#: a workshop repo's ``CLAUDE.md`` a deliverable.
_NOT_KNOWLEDGE = frozenset({"claude.md", "_index.md"})


def _held_place(rel: str, held: Collection[str], documents: tuple[str, ...] = _DOCUMENTS) -> tuple[bool, _Place | None]:
    """``(under a held folder, place)``. A file under a folder the vault already holds is an
    artifact of that folder's entity — its claim ledger, that entity's claims — but not its
    readme, which that entity was made from (carry-edits merges it), nor its agent config or
    derived index."""
    parts = rel.split("/")
    folder = next(("/".join(parts[:i]) for i in range(len(parts) - 1, 0, -1) if "/".join(parts[:i]) in held), None)
    if folder is None:
        return False, None
    name = parts[-1].lower()
    inner = rel[len(folder) + 1 :]
    if inner == "claims.yaml":
        return True, _Place("claim", parent_source=folder)
    if (inner.lower() == "readme.md") or inner.lower() in _NOT_KNOWLEDGE or not name.endswith(documents):
        return True, None
    bare_folder = _PREFIX.sub("", folder.rsplit("/", 1)[-1])
    stem = inner.rsplit(".", 1)[0]
    if name == "_index.md":
        stem = stem.rsplit("/", 1)[0]  # a subfolder's index is that subfolder's document
    return True, _Place("artifact", parent_source=folder, slug=f"{slugify(bare_folder, max_length=16)}-{slugify(stem, max_length=31)}")


def _place(rel: str, scope: SourceScope, documents: tuple[str, ...] = _DOCUMENTS) -> _Place | None:
    """The default kind, parent and slug for a source path, or ``None`` when there is none."""
    parts = rel.split("/")
    if parts[0] in _FOLDER_KINDS and len(parts) >= 3:
        return _folder_place(parts, scope, _FOLDER_KINDS[parts[0]], documents)
    kind = {"Inbox": "capture", "Calls": "call", "Journals": "journal", "Notes": "artifact", "Processes": "artifact"}.get(parts[0])
    if kind is None or not rel.lower().endswith(".md"):
        return None
    stem = parts[-1].rsplit(".", 1)[0]
    if kind in _DATE_PLACED:
        # Named by its date, which also places it (`{yyyy}/{mm}`): a call's id is the
        # recording's start as the recorder wrote it (`2026-08-20_16-30-33Z`), a
        # journal's its day. The source name is that id; one without a date gets one.
        if _DATE_ID.match(stem):
            return _Place(kind, id_=stem)
        return _Place(kind, id_=slugify(stem), needs_date=True)
    if stem.lower() in _NOT_DOCUMENTS:
        return None
    if stem.lower() == "readme" and len(parts) > 2:
        stem = parts[-2]  # a folder's readme is the folder's document: name it so
    return _Place(kind, slug=slugify(_PREFIX.sub("", stem)))


#: Top folders whose numbered subfolders are each one entity of a kind.
_FOLDER_KINDS = {"Researches": "research", "Projects": "project"}

#: Under a project, a document that is a decision or a signal by its declared kind or its
#: folder (k-full-text): the deep pass the July import skipped.
_AS_DECISION = (frozenset({"decision", "adr"}), frozenset({"decisions"}))
_AS_SIGNAL = (frozenset({"signal"}), frozenset({"signal", "signals"}))
_NOT_ENTRIES = frozenset({"readme", "index", "_index"})
_SIGNAL_DATE_KEYS = ("date", "date_observed", "observed", "created")
_LEADING_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}[-_]?")
#: A decision's own numbering in its title (``0001 — Go``, ``ADR-0003: Go``): the vault numbers it.
_DECISION_NUMBER = re.compile(r"^(?:ADR[- ]?)?\d+[a-z]?\s*[:\u2014\u2013.-]\s*", re.IGNORECASE)


def _routed(place: _Place, rel: str, frontmatter: Mapping[str, Any], report: PrepReport) -> tuple[_Place, str | None]:
    """``(place, date)``: a project's artifact that is a decision or a dated signal takes
    that kind; a signal with no date stays an artifact and is reported."""
    if place.kind != "artifact" or not (place.parent_source or "").startswith("Projects/"):
        return place, None
    stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if stem.lower() in _NOT_ENTRIES or not rel.endswith(".md"):
        return place, None
    declared = str(frontmatter.get("kind") or frontmatter.get("type") or "").lower()
    folders = {f.lower() for f in rel.split("/")[2:-1]}
    bare = _LEADING_DATE.sub("", stem) if _LEADING_DATE.match(stem) else _PREFIX.sub("", stem)
    slug = slugify(bare, fallback="") or place.slug
    if declared in _AS_DECISION[0] or (folders & _AS_DECISION[1]):
        return _Place("decision", parent_source=place.parent_source, slug=slug), None
    if declared in _AS_SIGNAL[0] or (folders & _AS_SIGNAL[1]):
        values = [str(frontmatter.get(k) or "") for k in _SIGNAL_DATE_KEYS] + [stem]
        date = next((m.group(1) for v in values if (m := _ANY_DATE.search(v))), None)
        if date is None:
            report.fallback.append(f"{rel} → artifact: signal needs date")
            return place, None
        return _Place("signal", parent_source=place.parent_source, slug=slug), date
    return place, None


#: A derived index and a fill-in template beside documents: not documents themselves.
_NOT_DOCUMENTS = frozenset({"_index", "_template"})


def _named_by_slug(schema: EntityType) -> bool:
    """A kind whose id is its slug, so the slug must be unique among that kind's entities."""
    return not ({"id", "n"} & set(schema.placement.placeholders))


def _free(slug: str, taken: set[str], *, sep: str = "-", limit: int = 48) -> str:
    """``slug``, or ``slug-2``, ``slug-3``… — the first no entity of the kind holds."""
    candidate, n = slug, 1
    while candidate in taken:
        n += 1
        candidate = f"{slug[: limit - len(str(n)) - 1]}{sep}{n}"
    taken.add(candidate)
    return candidate


def _read(rel: str, data: bytes, report: PrepReport) -> tuple[dict[str, Any], str, str | None]:
    """``(frontmatter, body, attachment)`` of a source file. A PDF is its own attachment,
    with a one-line body until the projection job reads it; a file whose frontmatter does
    not parse keeps it in the body and is reported."""
    if rel.lower().endswith(".pdf"):
        return {}, f"The attached `{rel.rsplit('/', 1)[-1]}`.", rel
    text = data.decode("utf-8", errors="replace")
    try:
        doc = documents.parse(text)
    except documents.DocumentError:
        try:
            doc = documents.parse(_quote_colon_values(text))
        except documents.DocumentError:
            report.unparsed.append(rel)
            return {}, text, None
        report.repaired.append(rel)
    return dict(doc.frontmatter), doc.body, None


_BLOCK_INDICATOR = re.compile(r"^[|>][+-]?\d?[+-]?\s*(#.*)?$")
_KEY_LINE = re.compile(r"^(\s*)([A-Za-z_][\w-]*): (.+)$")
_ITEM_LINE = re.compile(r"^(\s+- )(.+)$")
_ITEM_KEY = re.compile(r"^([A-Za-z_][\w-]*): (.+)$")


def _requoted(value: str) -> str:
    """``value`` single-quoted when YAML would misread it as written, else unchanged.

    Three shapes K writes: a plain scalar holding ``: `` (read as a nested mapping), a
    value opening with a quote and running on after it (``"Micro apps" named as…``), and
    a double-quoted string with bare ``"`` inside it.
    """
    v = value.rstrip()
    if v[:1] in "|>" and not _BLOCK_INDICATOR.match(v):
        return "'" + v.replace("'", "''") + "'"  # `>8,000 of …` is text, not a folded block
    if v[:1] in "[{|>&*!":
        return value
    if v[:1] == '"':
        v = v.replace("\\'", "'")  # `\'` is no escape in a double-quoted YAML string
    if v[:1] == '"' and v.endswith('"') and len(v) > 1 and '"' not in v[1:-1].replace('\\"', ""):
        return v
    if v[:1] == "'" and v.endswith("'") and len(v) > 1:
        return value
    if v[:1] == '"' and v.endswith('"') and len(v) > 1:
        v = v[1:-1]
    elif v[:1] not in "\"'`@" and ": " not in v:  # YAML reserves a leading ` and @
        return value
    return "'" + v.replace("'", "''") + "'"


def _quote_colon_values(text: str) -> str:
    """``text`` with the frontmatter values YAML would misread re-quoted (:func:`_requoted`).

    The commonest malformed frontmatter in K (bead a2kay-lgl). Only the frontmatter block
    is touched — key values at any depth, list items and the keys of a mapping in a list
    (``- quote: "…" (posted July 5)``) — and only after a parse failed. A plain value
    wrapped onto indented lines is joined first; a block scalar's lines are left alone.
    """
    head, sep, rest = text.partition("\n---")
    if not text.startswith("---") or not sep:
        return text
    lines: list[str] = []
    block: int | None = None
    for raw in _unwrapped(head.split("\n")):
        indent = len(raw) - len(raw.lstrip())
        if block is not None and (not raw.strip() or indent > block):
            lines.append(raw)
            continue
        block = None
        key, item = _KEY_LINE.match(raw), _ITEM_LINE.match(raw)
        if key:
            if _BLOCK_INDICATOR.match(key.group(3).rstrip()):
                block = indent
            lines.append(f"{key.group(1)}{key.group(2)}: {_requoted(key.group(3))}")
        elif item:
            pair = _ITEM_KEY.match(item.group(2))
            requoted = f"{pair.group(1)}: {_requoted(pair.group(2))}" if pair else _requoted(item.group(2))
            lines.append(f"{item.group(1)}{requoted}")
        else:
            lines.append(raw)
    return "\n".join(lines) + sep + rest


def _unwrapped(lines: list[str]) -> list[str]:
    """A plain key value's continuation lines — deeper, neither a key nor an item — joined onto it."""
    out: list[str] = []
    owner: int | None = None
    for raw in lines:
        indent = len(raw) - len(raw.lstrip())
        if owner is not None and raw.strip() and indent > owner and not _KEY_LINE.match(raw) and not _ITEM_LINE.match(raw):
            out[-1] += " " + raw.strip()
            continue
        key = _KEY_LINE.match(raw)
        first = str(key.group(3)).lstrip()[:1] if key else ""
        owner = indent if key and first not in "|>[{\"'&*!" else None
        out.append(raw)
    return out


def _dated_id(place: _Place, rel: str, frontmatter: Mapping[str, Any], used: set[str]) -> str | None:
    """The id of a date-named kind, unique among its kind; ``None`` when no date is found.
    A clash takes ``_2`` — after a date, ``-`` would stop it reading as one."""
    id_ = place.id_
    if place.needs_date:
        date = _date_for(rel, frontmatter)
        if date is None:
            return None
        id_ = f"{date}_{id_}"
    return _free(id_, used, sep="_", limit=200)


def _title(stem: str, frontmatter: Mapping[str, Any], body: str) -> str:
    title = frontmatter.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    heading = _HEADING.search(body)
    if heading:
        return heading.group(1)
    return _PREFIX.sub("", stem).replace("-", " ").strip() or stem


def _entry_title(kind: str, rel: str, frontmatter: Mapping[str, Any], body: str) -> str:
    """A research by its own title, a project by its folder's, a decision without the
    source's numbering, anything else by :func:`_title`."""
    if kind == "research":
        return _research_title(frontmatter, rel.split("/")[1])
    stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    title = _title(rel.split("/")[1] if kind == "project" else stem, frontmatter, body)
    return (_DECISION_NUMBER.sub("", title) or title) if kind == "decision" else title


_NUMBERED_TITLE = re.compile(r"^R?\d+[a-z]?\s*[:\u2014\u2013-]\s*")


def _research_title(frontmatter: Mapping[str, Any], folder: str) -> str:
    """The research's own title (K's ``title``, else its ``name``) without the source's
    ``R165:`` numbering (the vault mints its own), or the folder's name when the source left
    a template placeholder or none — a research readme's first heading is a section
    (``Verdict first``), not its name."""
    for key in ("title", "name"):
        title = frontmatter.get(key)
        if isinstance(title, str) and title.strip() and "{" not in title:
            return _NUMBERED_TITLE.sub("", title.strip())
    name = _PREFIX.sub("", folder).replace("-", " ").strip()
    return name[:1].upper() + name[1:]


#: K claim-ledger status -> claim status. A ledger row is a finding the research stands
#: behind (`active`), one it no longer does (`superseded`), or one in dispute.
_LEDGER_STATUS = {"active": "supported", "contested": "contested", "superseded": "retired"}
_LEDGER_ASIDE = ("id", "confidence", "volatility", "topics", "first_seen", "last_verified")
_LEDGER_LINKS = ("depends_on", "contradicts", "superseded_by")


def _ledger(rel: str, data: bytes, place: _Place) -> list[Entry]:
    """A K claim ledger (``claims.yaml``), one claim per row (ADR 0043: a hypothesis, a
    finding and R167's ledger rows are all claims). Confidence is not a field (ADR 0043
    rule 4): it and the ledger's bookkeeping stay under ``extra.k_claim``. Sources and the
    log go into the body; ``depends_on``, ``contradicts`` and ``superseded_by`` become
    links to the sibling rows, wired by the writer once every row exists."""
    ledger: dict[str, Any] = _yaml.load(data.decode("utf-8")) or {}
    rows: list[dict[str, Any]] = ledger.get("claims") or []
    entries: list[Entry] = []
    for row in rows:
        text = str(row.get("text", "")).strip()
        lines = ["## Claim", "", text]
        if row.get("sources"):
            lines += ["", "## Sources", "", *(f"- {src}" for src in row["sources"])]
        if row.get("log"):
            lines += ["", "## Trail", "", *(f"- {e.get('date')} {e.get('event')}: {e.get('note', '')}".rstrip(": ") for e in row["log"])]
        relations = row.get("relations") or {}
        targets = [(name, t) for name in _LEDGER_LINKS for t in _as_list(relations.get(name))]
        frontmatter: dict[str, Any] = {
            "title": text,
            "status": _LEDGER_STATUS.get(str(row.get("status")), "open"),
            "extra": {"k_claim": {k: row[k] for k in _LEDGER_ASIDE if k in row}},
        }
        entries.append(
            Entry(
                source_path=f"{rel}#{row.get('id')}",
                source_hash=source_hash(repr(sorted(row.items())).encode("utf-8")),
                target_kind="claim",
                frontmatter=frontmatter,
                clean_body="\n".join(lines) + "\n",
                relations=[{"name": name, "target": f"{rel}#{t}"} for name, t in targets],
                parent_source=place.parent_source,
            )
        )
    return entries


def _as_list(value: object) -> list[str]:
    if value is None or value == "":
        return []
    items: list[object] = value if isinstance(value, list) else [value]
    return [str(v) for v in items]


#: A K inbox status -> capture status, for values the capture enum does not hold. The
#: original stays under ``extra.k_frontmatter``. `resolved` and kin are `triaged`, not
#: `absorbed`: absorbed requires the entity it became, which the source does not name.
_CAPTURE_STATUS = {
    "incubated": "parked",
    "resolved": "triaged",
    "researched": "triaged",
    "consolidated": "triaged",
    "failed": "dropped",
    "archived": "dropped",
}


def _mapped_status(kind: str, source: Mapping[str, Any]) -> str | None:
    if kind != "capture" or "status" not in source:
        return None
    return _CAPTURE_STATUS.get(str(source["status"]).strip().lower(), "new")


def _shape_fits(type_: str, value: object) -> bool:
    """Whether ``value`` has the shape a scalar or list-of-scalar type names. Other types
    (objects, inline kinds) are left to the kind's own validation."""
    scalar: dict[str, type | tuple[type, ...]] = {
        "string": str,
        "datetime": (str, dt.date),
        "date": (str, dt.date),
        "int": int,
        "integer": int,
        "number": (int, float),
        "bool": bool,
    }
    if type_ in {"datetime", "date"} and isinstance(value, str):
        return _is_timestamp(value)  # `unknown` has the shape and is no date
    if type_ in scalar:
        numeric = type_ in {"int", "integer", "number"}
        return isinstance(value, scalar[type_]) and not (numeric and isinstance(value, bool))
    inner = type_[5:-1] if type_.startswith("list[") else ""
    if inner in scalar:
        items: list[object] = list(value) if isinstance(value, list) else []
        return isinstance(value, list) and all(_shape_fits(inner, v) for v in items)
    return True


def _accepts(spec: FieldSpec, value: object) -> bool:
    """Whether the kind takes ``value`` as written. Links and inline items never: a source
    link names a source file, not an entity, and the write gate refuses a broken one."""
    if spec.link_target is not None or spec.node_kind is not None:
        return False
    if not _shape_fits(spec.type, value):
        return False
    allowed = spec.allowed_values
    if allowed is None:
        return True
    values = value if isinstance(value, list) else [value]
    return all(isinstance(v, str) and v in allowed for v in values)


def _split(frontmatter: Mapping[str, Any], schema: EntityType) -> dict[str, Any]:
    """Fields the kind declares and accepts kept; the rest under ``extra.k_frontmatter``;
    ``created`` kept if it parses."""
    declared = {f.name: f for f in schema.fields}
    kept: dict[str, Any] = {}
    aside: dict[str, Any] = {}
    for key, value in frontmatter.items():
        spec = declared.get(key)
        if (spec is not None and key != "extra" and _accepts(spec, value)) or (key == "created" and _is_timestamp(value)):
            kept[key] = value
        else:
            aside[key] = value
    if aside:
        kept["extra"] = {"k_frontmatter": aside}
    return kept


def _unmet_aside(frontmatter: dict[str, Any], schema: EntityType) -> None:
    """A value that switches on a kind rule whose required field the source never set
    (``status: superseded`` naming no successor) goes under ``extra.k_frontmatter``: kept,
    not refused at write time."""
    for condition in schema.conditions:
        on = all(frontmatter.get(k) == v or (isinstance(v, list) and frontmatter.get(k) in v) for k, v in condition.when.items())
        missing = any(not frontmatter.get(f) for f in condition.require)
        none_of = bool(condition.require_one_of) and not any(frontmatter.get(f) for f in condition.require_one_of)
        if on and (missing or none_of):
            extra: dict[str, Any] = frontmatter.setdefault("extra", {})
            aside: dict[str, Any] = extra.setdefault("k_frontmatter", {})
            for key in condition.when:
                aside[key] = frontmatter.pop(key)


def _is_timestamp(value: object) -> bool:
    try:
        return parse_timestamp(value) is not None
    except (TypeError, ValueError):
        return False


def prep(
    scope: SourceScope,
    rels: Iterable[str],
    schemas: Mapping[str, EntityType],
    manifest: Manifest,
    *,
    taken: Mapping[str, set[str]] | None = None,
    source_links: Mapping[str, str] | None = None,
    held: Collection[str] = (),
    text_documents: bool = False,
) -> PrepReport:
    """Write one manifest entry per mappable path in ``rels``; report the rest.

    ``taken`` holds the ids each kind already uses in the vault: a slug-named kind's id is
    its slug, unique across the vault (ADR 0043), so a second ``analysis`` becomes
    ``analysis-2`` here rather than a refused create mid-run. ``source_links`` maps a
    linked source path to its entity's ``type/id``, for rewriting body links. ``held``
    names the folders the vault already holds: a file under one is that entity's artifact.
    ``text_documents`` also takes ``.txt`` and ``.vtt`` files as documents — for a chosen
    list: most such files in a project are data (URL lists, logs), not writing.
    """
    report = PrepReport()
    used = {kind: set(ids) for kind, ids in (taken or {}).items()}
    selected = set(rels)
    links = _Links(source_links or {}, taken or {}, siblings=selected)
    header = manifest.read_header() or ManifestHeader()
    manifest.write_header(header.model_copy(update={"source_root": str(scope.root)}))
    for rel in sorted(selected):
        documents = _TEXT_DOCUMENTS if text_documents else _DOCUMENTS
        under_held, place = _held_place(rel, held, documents)
        if not under_held:
            place = _place(rel, scope, documents)
        if place is None or place.kind not in schemas:
            report.unmapped.append(rel)
            continue
        data = (scope.root / rel).read_bytes()
        if place.kind == "claim":
            for entry in _ledger(rel, data, place):
                manifest.write_entry(entry)
            report.written.append(rel)
            continue
        stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        source_fm, body, attachment = _read(rel, data, report)
        if not (body.strip() or source_fm or attachment):
            report.unmapped.append(rel)  # an empty file holds nothing to migrate
            continue
        place, date = _routed(place, rel, source_fm, report)
        id_ = _dated_id(place, rel, source_fm, used.setdefault(place.kind, set())) if place.id_ else None
        if place.id_ and id_ is None:
            if place.kind != "journal":
                report.unmapped.append(rel)
                continue
            # A page kept among the journals with no date anywhere is a document, not a day.
            report.fallback.append(f"{rel} → artifact: journal needs date")
            place = _Place("artifact", slug=slugify(_PREFIX.sub("", stem), fallback="") or "untitled")
        schema = schemas[place.kind]
        slug = place.slug
        body = links.rewrite(body)
        frontmatter = _split(source_fm, schema)
        mapped = _mapped_status(place.kind, source_fm)
        if mapped is not None and "status" not in frontmatter:
            frontmatter["status"] = mapped
        if date is not None and "date" not in frontmatter:
            frontmatter["date"] = date
        _unmet_aside(frontmatter, schema)
        frontmatter["title"] = _entry_title(place.kind, rel, source_fm, body)
        if slug:
            frontmatter["slug"] = _free(slug, used.setdefault(place.kind, set())) if _named_by_slug(schema) else slug
        manifest.write_entry(
            Entry(
                source_path=rel,
                source_hash=source_hash(data),
                target_kind=place.kind,
                id=id_,
                frontmatter=frontmatter,
                clean_body=body,
                parent_source=place.parent_source,
                attachment=attachment,
            )
        )
        report.written.append(rel)
    report.links_rewritten, report.links_deferred, report.links_as_text = links.rewritten, links.deferred, links.as_text
    return report


__all__ = ["PrepReport", "prep"]
