"""Manifest entries for a corpus whose files declare their own kind (p160-conversion).

K's P160 keeps a typed graph of its own — signals, hypotheses, mechanisms, questions,
decisions, probes — each file carrying ``kind:``, a legacy ``id:`` (``S001``) and link
lists of legacy ids. ADR 0043 built ontology v2 from it, so a table maps each kind, its
values and its links onto v2. What the table cannot place is kept: the whole source
frontmatter under ``extra.k_frontmatter``.

Links: a link list becomes relations to the target file's entry, the v2 field chosen by
the target's id prefix (an ``H`` in a hypothesis's ``supported_by`` is ``depends_on``,
not ``evidence``). An inverse field is written on its target. Body ``[[S001]]`` links
defer to the writer. An id that names no file is reported, never dropped silently.

Beside :mod:`a2kay.cli.migration_prep`, whose reading, field filtering and link helpers
it shares.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatch
from typing import TYPE_CHECKING, Any, cast

from a2kay.cli.migration_prep import _PREFIX, PrepReport, _free, _Links, _named_by_slug, _read, _split
from a2kay.core.slug import slugify
from a2kay.services.migration.manifest import Entry, ManifestHeader, source_hash

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from a2kay.core.schema import EntityType
    from a2kay.services.migration.manifest import Manifest
    from a2kay.services.migration.source_scope import SourceScope


@dataclass(frozen=True)
class KindMap:
    """How one source kind becomes one v2 kind."""

    kind: str
    #: Per v2 field: source value -> v2 value, for values the v2 enum lacks.
    values: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: Source scalar field -> v2 field (``date_observed`` -> ``date``). Two source fields
    #: renamed to one v2 field: the first present wins (``observed``, else ``created``).
    renames: Mapping[str, str] = field(default_factory=dict)
    #: v2 fields set whatever the source says.
    fixed: Mapping[str, Any] = field(default_factory=dict)
    #: Source link field -> {target id prefix or ``*`` -> v2 field on this entity}.
    links: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: Source link field -> {target id prefix or ``*`` -> v2 field on the TARGET, pointing back}.
    inverse: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: v2 link fields that hold one link: a second target is named in the body instead.
    single: frozenset[str] = frozenset()
    #: A bold lead-in (``**Pre-registered outcomes.**``) -> the ``## heading`` a kind condition requires.
    headings: Mapping[str, str] = field(default_factory=dict)
    #: v2 link field a kind condition needs but the source never set -> (a word on the body
    #: line that names it, the id prefixes it may name). ``superseded by [[S441]]``.
    recover: Mapping[str, tuple[str, frozenset[str]]] = field(default_factory=dict)
    #: A ``done`` entity's ``result:`` text becomes a signal its ``result`` field links.
    result_signal: bool = False
    #: Source field -> body ``## heading`` it is written under: content no v2 field holds.
    sections: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Corpus:
    kinds: Mapping[str, KindMap]
    #: The file holding ``## T<n> — title`` sections, each a v2 question of kind tension.
    tensions: str = "tensions.md"
    #: Folder globs, matched against every folder of a path: code, tool state, raw dumps.
    skip_folders: frozenset[str] = frozenset({"tools"})
    #: How a closed tension names what closed it.
    tension_recover: Mapping[str, tuple[str, frozenset[str]]] = field(default_factory=dict)


@dataclass
class TypedReport(PrepReport):
    #: ``<source file> → <legacy id>`` for each link naming no file.
    dangling: list[str] = field(default_factory=list)
    #: Source files the vault already holds, not drafted again.
    existing: list[str] = field(default_factory=list)
    #: ``<source file> → artifact: <kind> needs <field>`` for a file whose source lacks a
    #: field its mapped kind requires, filed as an artifact instead of given a made-up value.
    fallback: list[str] = field(default_factory=list)


_SUPERSEDE = {"superseded_by": {"*": "superseded_by"}}

P160 = Corpus(
    kinds={
        "project": KindMap("project", fixed={"horizon": "ongoing"}),
        "signal": KindMap(
            "signal",
            values={
                "nature": {
                    "claim": "assertion",
                    "defect": "experience",
                    "observation": "assertion",
                    "mechanism": "assertion",
                    "constraint": "assertion",
                },
                "strength": {"anecdote": "asserted", "vendor-claim": "asserted", "reasoned": "asserted", "observed": "reported"},
                "status": {"stale": "live", "refuted": "withdrawn"},
            },
            renames={"date_observed": "date"},
            links=_SUPERSEDE,
            inverse={"feeds": {"H": "evidence"}, "supersedes": {"S": "superseded_by"}},
            recover={"superseded_by": ("superseded", frozenset({"S"}))},
        ),
        "hypothesis": KindMap(
            "claim",
            values={"status": {"superseded": "retired"}},
            links={
                "supported_by": {"S": "evidence", "H": "depends_on"},
                "contradicted_by": {"S": "counter_evidence", "H": "contradicts"},
                "depends_on": {"H": "depends_on"},
                "refuted_by": {"S": "refuted_by"},
                "superseded_by": {"H": "superseded_by"},
            },
            inverse={"addresses": {"M": "supported_by"}},
        ),
        "mechanism": KindMap(
            "option",
            values={"status": {"partial": "built"}},
            links={"addresses": {"H": "supported_by"}, "depends_on": {"M": "depends_on"}},
        ),
        "question": KindMap(
            "question",
            fixed={"kind": "blocking"},
            links={"blocks": {"*": "about"}},
            recover={"answered_by": ("answer", frozenset({"D", "P", "S"}))},
        ),
        "decision": KindMap(
            "decision",
            values={"status": {"active": "accepted"}},
            renames={"decided": "date"},
            links={"from_hypotheses": {"H": "based_on"}, "superseded_by": {"D": "superseded_by"}},
            inverse={"supersedes": {"D": "superseded_by"}, "settles": {"*": "answered_by"}},
        ),
        "probe": KindMap(
            "probe",
            links={"tests": {"H": "tests"}, "settles": {"*": "settles"}},
            single=frozenset({"settles"}),
            headings={"Pre-registered outcomes.": "Outcomes"},
            result_signal=True,
        ),
        "cluster": KindMap("artifact", links={"feeds": {"*": "about"}}),
    },
    tension_recover={"answered_by": ("close", frozenset({"D", "P", "S"}))},
)

_WAVE = KindMap("artifact", values={"status": {"complete": "delivered"}})

P126 = Corpus(
    kinds={
        "finding": KindMap(
            "signal",
            renames={"observed": "date", "created": "date", "status": "strength"},
            values={
                "strength": {
                    "single-source": "reported",
                    "active": "reported",
                    "multi-source": "documented",
                    "confirmed": "documented",
                    "contested": "asserted",
                    "derived": "asserted",
                    "blocked": "asserted",
                }
            },
            links={"waves": {"W": "evidence"}, "waves_referencing": {"W": "evidence"}},
            inverse={"supersedes": {"F": "superseded_by"}},
            sections={"evidence": "Evidence", "conditions": "Caveats"},
        ),
        "hypothesis": KindMap("claim"),
        "opportunity": KindMap("option"),
        "decision": KindMap("decision", renames={"decided": "date", "created": "date"}),
        "wave": _WAVE,
        "campaign-wave": _WAVE,
    },
    skip_folders=frozenset({"*-raw"}),
)

_ID_PREFIX = re.compile(r"^([A-Za-z]+)")
#: A legacy id on a line: linked (``[[S441]]``) or written plain (``see S144``).
_LINE_ID = re.compile(r"(?<![\w/#-])([A-Z]+\d+)(?![\w-])")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TENSION = re.compile(r"^## (T\d+) — (.+)$", re.MULTILINE)
_NEXT_SECTION = re.compile(r"^## ", re.MULTILINE)
_H1 = re.compile(r"^# (.+)$", re.MULTILINE)
_SLUG_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)+$")


@dataclass
class _Draft:
    source_path: str
    data: bytes
    kind: str
    frontmatter: dict[str, Any]
    body: str
    relations: list[dict[str, str]] = field(default_factory=list)


def _prefix(legacy_id: str) -> str:
    match = _ID_PREFIX.match(legacy_id)
    return match.group(1).upper() if match else ""


def _ids(value: object) -> list[str]:
    if value is None or value == "":
        return []
    items: list[object] = list(value) if isinstance(value, list) else [value]
    return [str(v) for v in items if v not in (None, "")]


def _title(frontmatter: Mapping[str, Any], body: str, rel: str) -> str:
    """``title``; else ``name`` — unless it is a slug and the body has a heading."""
    if frontmatter.get("title"):
        return str(frontmatter["title"])
    name = str(frontmatter.get("name") or "")
    heading = _H1.search(body)
    if heading and (not name or _SLUG_NAME.match(name)):
        return heading.group(1).strip()
    return name or rel.rsplit("/", 1)[-1].removesuffix(".md")


def _field_sections(frontmatter: Mapping[str, Any], sections: Mapping[str, str]) -> str:
    """Each named source field as a ``## heading`` section; a list item per line."""
    out = ""
    for name, heading in sections.items():
        value: object = frontmatter.get(name)
        if isinstance(value, list):
            lines = [f"- {_item(i)}" for i in cast("list[object]", value) if i not in (None, "")]
        else:
            lines: list[str] = [] if value in (None, "", {}) else [_item(value)]
        if lines:
            out += f"\n\n## {heading}\n\n" + "\n".join(lines) + "\n"
    return out


def _item(value: object) -> str:
    if isinstance(value, dict):
        return "; ".join(f"{k}: {v}" for k, v in cast("dict[object, object]", value).items())
    return str(value).strip()


def _sources_section(frontmatter: Mapping[str, Any]) -> str:
    sources = _ids(frontmatter.get("sources"))
    return "\n\n## Sources\n\n" + "\n".join(f"- {s}" for s in sources) + "\n" if sources else ""


def _tension_drafts(rel: str, body: str) -> list[_Draft]:
    """One question of kind tension per ``## T<n> — title`` section."""
    drafts: list[_Draft] = []
    for match in _TENSION.finditer(body):
        start = match.end()
        following = _NEXT_SECTION.search(body, start)
        text = body[start : following.start() if following else len(body)].strip()
        heading = match.group(2)
        title = heading.split(" — ")[0].strip().strip("*").strip()
        status = "answered" if "CLOSED" in heading.upper() else "open"
        section = f"## {match.group(1)} — {heading}\n\n{text}\n"
        drafts.append(
            _Draft(
                source_path=f"{rel}#{match.group(1)}",
                data=section.encode("utf-8"),
                kind="question",
                frontmatter={"title": title, "kind": "tension", "status": status},
                body=section,
            )
        )
    return drafts


class _Converter:
    """One run over one folder: read every file, draft entries, map fields, link, write."""

    def __init__(
        self, scope: SourceScope, folder: str, schemas: Mapping[str, EntityType], mapping: Corpus, existing: Collection[str]
    ) -> None:
        self.scope, self.folder, self.schemas, self.mapping, self.existing = scope, folder, schemas, mapping, existing
        self.report = TypedReport()
        self.sources: dict[str, tuple[dict[str, Any], str, bytes]] = {}
        self.drafts: dict[str, _Draft] = {}
        self.by_id: dict[str, str] = {}
        # Listed, not probed: a case-insensitive disk answers `readme.md` for `README.md`.
        names = {p.name for p in (scope.root / folder).iterdir()} if (scope.root / folder).is_dir() else set()
        self.readme = next((f"{folder}/{n}" for n in ("readme.md", "README.md") if n in names), None)
        self.bare_folder = _PREFIX.sub("", folder.rsplit("/", 1)[-1])
        # A project the vault already holds is named by its folder (D1).
        self.parent = folder if folder in existing else self.readme

    def read(self) -> None:
        """Every file first: links name each other by legacy id, in both directions."""
        for rel in sorted(r for r, excluded in self.scope.walk((self.folder,)) if not excluded):
            inner = rel.removeprefix(f"{self.folder}/")
            skipped = any(fnmatch(f, g) for f in inner.split("/")[:-1] for g in self.mapping.skip_folders)
            if rel in self.existing or (rel == self.readme and self.folder in self.existing):
                self.report.existing.append(rel)
                continue
            if not rel.endswith(".md") or inner.endswith("_index.md") or skipped:
                self.report.unmapped.append(rel)
                continue
            data = (self.scope.root / rel).read_bytes()
            frontmatter, body, _ = _read(rel, data, self.report)
            self.sources[rel] = (frontmatter, body, data)
        self.by_id = {str(fm["id"]): rel for rel, (fm, _, _) in self.sources.items() if fm.get("id") not in (None, "")}

    def draft(self) -> None:
        tensions = f"{self.folder}/{self.mapping.tensions}"
        for rel, (fm, body, data) in self.sources.items():
            kind_map = self.mapping.kinds.get(str(fm.get("kind")))
            title = _title(fm, body, rel)
            text = _as_headings(body, kind_map.headings) if kind_map else body
            text += _field_sections(fm, kind_map.sections) if kind_map else ""
            self.drafts[rel] = _Draft(rel, data, kind_map.kind if kind_map else "artifact", {"title": title}, text + _sources_section(fm))
            if kind_map and kind_map.result_signal and str(fm.get("status")) == "done" and fm.get("result"):
                self._result_signal(rel, fm)
            if rel == tensions:
                for tension in _tension_drafts(rel, body):
                    self.drafts[tension.source_path] = tension
                    self.by_id[tension.source_path.rsplit("#", 1)[1]] = tension.source_path

    def _result_signal(self, rel: str, fm: Mapping[str, Any]) -> None:
        """A done probe's result, as the signal its ``result`` field links (D4)."""
        text = str(fm["result"])
        date = _DATE.search(text) or _DATE.search(str(fm.get("opened") or ""))
        source = f"{rel}#result"
        self.drafts[source] = _Draft(
            source,
            text.encode("utf-8"),
            "signal",
            {
                "title": f"{fm.get('id')} result",
                "date": date.group(0) if date else None,
                "nature": "measurement",
                "strength": "reported",
                "status": "live",
            },
            text + "\n",
        )
        self.drafts[rel].relations.append({"name": "result", "target": source})

    def recover(self) -> None:
        """Fill a link a kind condition needs from the body line that names it."""
        for rel, (fm, _, _) in self.sources.items():
            kind_map = self.mapping.kinds.get(str(fm.get("kind")))
            if kind_map and kind_map.recover:
                self._recover(self.drafts[rel], kind_map.recover)
        prefix = f"{self.folder}/{self.mapping.tensions}#"
        for source, draft in list(self.drafts.items()):
            if source.startswith(prefix) and draft.kind == "question":
                self._recover(draft, self.mapping.tension_recover)
                if draft.frontmatter.get("status") == "answered" and not any(r["name"] == "answered_by" for r in draft.relations):
                    self._closing_signal(source, draft)

    def _closing_signal(self, source: str, tension: _Draft) -> None:
        """A tension closed by evidence no entity holds: that evidence, its first paragraph
        after the heading, as the signal its ``answered_by`` links (D4)."""
        paragraphs = [p.strip() for p in tension.body.split("\n\n")[1:] if p.strip()]
        text = paragraphs[0] if paragraphs else tension.body
        date = _DATE.search(tension.body.split("\n", 1)[0])
        closing = f"{source}-closing"
        self.drafts[closing] = _Draft(
            closing,
            text.encode("utf-8"),
            "signal",
            {
                "title": f"{source.rsplit('#', 1)[1]} closing evidence",
                "date": date.group(0) if date else None,
                "nature": "measurement",
                "strength": "reported",
                "status": "live",
            },
            text + "\n",
        )
        tension.relations.append({"name": "answered_by", "target": closing})

    def _recover(self, draft: _Draft, rules: Mapping[str, tuple[str, frozenset[str]]]) -> None:
        schema = self.schemas.get(draft.kind)
        if schema is None:
            return
        needed = {n for c in schema.conditions if c.holds(draft.frontmatter) for n in (*c.require, *c.require_one_of)}
        have = {r["name"] for r in draft.relations}
        for name, (word, prefixes) in rules.items():
            if name not in needed or name in have:
                continue
            for line in self.sources.get(draft.source_path, (None, draft.body))[1].splitlines():
                if word not in line.lower():
                    continue
                found = [i for i in _LINE_ID.findall(line) if _prefix(i) in prefixes and i in self.by_id]
                if found:
                    draft.relations.append({"name": name, "target": self.by_id[found[0]]})
                    break

    def map_fields(self) -> None:
        for rel, (fm, _, _) in self.sources.items():
            draft, kind_map = self.drafts[rel], self.mapping.kinds.get(str(fm.get("kind")))
            schema = self.schemas.get(draft.kind)
            if schema is None:
                continue
            link_fields = set(kind_map.links) | set(kind_map.inverse) | set(kind_map.sections) if kind_map else set()
            plain = {k: v for k, v in fm.items() if k not in {"kind", "id", "name", "title", *link_fields}}
            if kind_map:
                plain = _renamed(plain, kind_map)
            fields = _split(plain, schema)
            fields.pop("extra", None)
            fields.update(kind_map.fixed if kind_map else {})
            # Links come later, from relations; only a plain value can be missing for good.
            plain_fields = (f for f in schema.fields if f.required and f.link_target is None and f.node_kind is None)
            missing = [f.name for f in plain_fields if f.name not in fields and f.name not in draft.frontmatter]
            if missing and draft.kind != "artifact":
                self.report.fallback.append(f"{rel} → artifact: {draft.kind} needs {', '.join(missing)}")
                draft.kind = "artifact"
                fields.clear()
            draft.frontmatter.update(fields)
            draft.frontmatter["extra"] = {"k_frontmatter": dict(fm)}

    def _kind_map(self, rel: str) -> KindMap | None:
        """The source kind's mapping, unless the file fell back to an artifact."""
        kind_map = self.mapping.kinds.get(str(self.sources[rel][0].get("kind")))
        return kind_map if kind_map and self.drafts[rel].kind == kind_map.kind else None

    def _target(self, legacy_id: str, rel: str) -> str | None:
        target = self.by_id.get(legacy_id)
        if target is None:
            self.report.dangling.append(f"{rel} → {legacy_id}")
        return target

    def link(self) -> None:
        for rel, (fm, _, _) in self.sources.items():
            kind_map = self._kind_map(rel)
            if kind_map is None:
                continue
            draft = self.drafts[rel]
            for name, routes in kind_map.links.items():
                for legacy_id in _ids(fm.get(name)):
                    target, v2 = self._target(legacy_id, rel), _route(routes, legacy_id)
                    if target is None or v2 is None:
                        continue
                    if v2 in kind_map.single and any(r["name"] == v2 for r in draft.relations):
                        draft.body += f"\n\nAlso {name}: {legacy_id}.\n"
                        continue
                    draft.relations.append({"name": v2, "target": target})
            for name, routes in kind_map.inverse.items():
                for legacy_id in _ids(fm.get(name)):
                    target, v2 = self._target(legacy_id, rel), _route(routes, legacy_id)
                    if target is None or v2 is None or target not in self.drafts or self._kind_map(target) is None:
                        continue
                    pointed = self.drafts[target]
                    # The target may already name this file, under any field: no second edge.
                    if not any(r["target"] == rel for r in pointed.relations) and not _names(self.sources.get(target), fm.get("id")):
                        pointed.relations.append({"name": v2, "target": rel})

    def write(self, manifest: Manifest, taken: Mapping[str, set[str]], source_links: Mapping[str, str]) -> None:
        used = {kind: set(ids) for kind, ids in taken.items()}
        links = _Links(source_links, taken, siblings=self.drafts.keys(), aliases=dict(self.by_id))
        for rel, draft in sorted(self.drafts.items()):
            slug = self._slug(rel, draft, used)
            if slug:
                draft.frontmatter["slug"] = slug
            manifest.write_entry(
                Entry(
                    source_path=rel,
                    source_hash=source_hash(draft.data),
                    target_kind=draft.kind,
                    frontmatter=draft.frontmatter,
                    clean_body=links.rewrite(draft.body),
                    relations=draft.relations,
                    parent_source=None if rel == self.readme else self.parent,
                )
            )
            self.report.written.append(rel)
        self.report.links_rewritten, self.report.links_deferred, self.report.links_as_text = links.rewritten, links.deferred, links.as_text

    def _slug(self, rel: str, draft: _Draft, used: dict[str, set[str]]) -> str | None:
        """The project's folder name; a vault-unique slug for a slug-named kind (D3)."""
        if draft.kind == "project":
            return slugify(self.bare_folder)
        if not _named_by_slug(self.schemas[draft.kind]):
            return None
        inner = rel.removeprefix(f"{self.folder}/").removesuffix(".md").replace("#", "-")
        if draft.kind == "signal":
            stem = inner.rsplit("/", 1)[-1]
        else:
            stem = f"{slugify(self.bare_folder, max_length=16)}-{slugify(inner, max_length=31)}"
        return _free(slugify(stem), used.setdefault(draft.kind, set()))


def _as_headings(body: str, headings: Mapping[str, str]) -> str:
    """Each ``**<lead-in>**`` opening a line as ``## <heading>`` on a line of its own."""
    for lead, heading in headings.items():
        body = re.sub(rf"^\*\*{re.escape(lead)}\*\* *", f"## {heading}\n\n", body, flags=re.MULTILINE)
    return body


def _renamed(plain: dict[str, Any], kind_map: KindMap) -> dict[str, Any]:
    """Source fields under their v2 names, with values the v2 enum lacks mapped."""
    out = dict(plain)
    renamed: dict[str, Any] = {}
    for src, dst in kind_map.renames.items():
        if src in out:
            renamed.setdefault(dst, out.pop(src))
    out.update(renamed)
    for name, remap in kind_map.values.items():
        if name in out:
            out[name] = remap.get(str(out[name]), out[name])
    return out


def _route(routes: Mapping[str, str], legacy_id: str) -> str | None:
    return routes.get(_prefix(legacy_id)) or routes.get("*")


def prep_typed(
    scope: SourceScope,
    folder: str,
    schemas: Mapping[str, EntityType],
    manifest: Manifest,
    *,
    mapping: Corpus,
    taken: Mapping[str, set[str]] | None = None,
    source_links: Mapping[str, str] | None = None,
    existing: Collection[str] = (),
) -> TypedReport:
    """Write one manifest entry per typed file, tension and document of ``folder``, but
    none for a source in ``existing`` — every ``k_source`` the vault holds (D1)."""
    header = manifest.read_header() or ManifestHeader()
    manifest.write_header(header.model_copy(update={"source_root": str(scope.root)}))
    run = _Converter(scope, folder, schemas, mapping, existing)
    run.read()
    run.draft()
    run.map_fields()
    run.link()
    run.recover()
    run.write(manifest, taken or {}, source_links or {})
    return run.report


def _names(source: tuple[dict[str, Any], str, bytes] | None, legacy_id: object) -> bool:
    """Whether a target's own frontmatter already links ``legacy_id`` in any field."""
    if source is None or legacy_id in (None, ""):
        return False
    return any(str(legacy_id) in _ids(v) for v in source[0].values() if isinstance(v, (list, str)))


__all__ = ["P126", "P160", "Corpus", "KindMap", "TypedReport", "prep_typed"]
