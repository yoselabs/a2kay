"""Convert a vault from the v1 kinds to ontology v2 (ontology-v2-conversion, ADR 0043).

File-level, because the kinds it converts (``scoping_doc``, ``timeline``, ``statement``…)
no longer load under the v2 ontology: a store built on v2 cannot read them. The work is
split in two so a dry run is the plan itself:

- :func:`plan` reads the vault and returns every file it would write, move or delete,
  the links it would rewrite, what it counted, and what blocks it. It writes nothing.
- :func:`apply` installs the v2 ontology into the vault and writes the plan.

Committing and the before/after validation belong to the caller (the CLI), which holds
the vault's components.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from a2kay.bootstrap.install import BOOTSTRAP_JOB_NAMES, resolve_pack_chain
from a2kay.core import frontmatter_io
from a2kay.core.entity import parse_timestamp
from a2kay.core.frontmatter_io import Document, FrontmatterError
from a2kay.core.slug import slugify
from a2kay.services.files.render import render_identity
from a2kay.services.ontology_store import OntologyStore, base_fields

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.schema import EntityType

#: Kinds ontology v2 removed; their definition files leave the vault's ontology folder.
REMOVED_KINDS = ("statement", "scoping_doc", "note", "timeline", "stage", "purchase_list", "dropped_file")

#: Stored status values per kind, mapped onto the v2 enum (spec: a declared table).
STATUS_MAP: dict[str, dict[str, str]] = {
    "decision": {"accepted": "accepted", "adopted": "accepted", "superseded": "superseded", "reversed": "reversed"},
    "signal": {"corroborated": "live", "live": "live", "superseded": "superseded", "withdrawn": "withdrawn"},
}
_PROPOSED = "proposed"

#: Old strength ladder → the five-step one.
STRENGTH_MAP = {"asserted": "asserted", "corroborated": "reported", "documented": "documented"}

_SKIP_DIRS = frozenset({".a2kay", ".git", ".obsidian"})
_CREATED_ONLY = re.compile(r"^-\s*Created\.?\s*$")
_LINK = re.compile(r"\[\[([A-Za-z_]+)/([^\]|#]+)")
#: What a claim's evidence may point at, before and after conversion.
_EVIDENCE_KINDS = frozenset({"signal", "source", "call", "artifact", "scoping_doc", "timeline", "note"})


@dataclass
class _File:
    rel: str
    fm: dict[str, Any]
    body: str

    @property
    def type(self) -> str:
        return str(self.fm.get("type") or "")

    @property
    def id(self) -> str:
        """The id the vault addresses this file by: frontmatter ``id``, else the name's."""
        if self.fm.get("id") not in (None, ""):
            return str(self.fm["id"])
        stem = Path(self.rel).parent.name if Path(self.rel).name.lower() == "readme.md" else Path(self.rel).stem
        match = re.match(r"^(\d+)-", stem)
        return str(int(match.group(1))) if match else stem


@dataclass
class Plan:
    """What a conversion would do. A dry run reports it; an apply writes it."""

    #: vault-relative path → the document to write there (new or rewritten).
    writes: dict[str, Document] = field(default_factory=dict)
    #: paths to remove (deleted entities and the old side of a move).
    deletes: set[str] = field(default_factory=set)
    #: old path → new path, for a file that moves (its attachments move with it).
    moves: dict[str, str] = field(default_factory=dict)
    #: ``type/id`` anchor → the anchor it became.
    links: dict[str, str] = field(default_factory=dict)
    counts: Counter[str] = field(default_factory=Counter)
    #: What stops an apply, one line each.
    blockers: list[str] = field(default_factory=list)
    #: Declared fallbacks that fired, one line each (for the report).
    notes: list[str] = field(default_factory=list)

    def touched(self) -> set[str]:
        return set(self.writes) | self.deletes


# --- the v2 ontology ----------------------------------------------------------


def _ontology_files(packs: Iterable[str]) -> dict[str, Path]:
    """``{file name: source}`` for the core kinds and a pack chain, later packs winning."""
    root = Path(str(Path(__file__).resolve().parents[2] / "bootstrap"))
    out: dict[str, Path] = {}
    for pack_dir in [root / "core", *(root / "packs" / name for name in packs)]:
        for yml in sorted((pack_dir / "ontology").glob("*.yml")):
            out[yml.name] = yml
    return out


def v2_schemas(pack: str) -> dict[str, EntityType]:
    """The v2 kinds the vault will have, loaded from the package (not the vault)."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, src in _ontology_files(resolve_pack_chain(pack)).items():
            shutil.copyfile(src, Path(tmp) / name)
        store = OntologyStore(dir_=Path(tmp))
        store.load()
        return dict(store.schemas)


def install_ontology(vault_ontology: Path, vault_jobs: Path, pack: str) -> list[str]:
    """Write the v2 kinds and bundled jobs into the vault; drop removed kinds' files.

    Not ``install_bootstrap(force=True)``: that would also overwrite the vault's own
    ingestion constitution, which accrues and is the owner's.
    """
    written: list[str] = []
    vault_ontology.mkdir(parents=True, exist_ok=True)
    for name, src in _ontology_files(resolve_pack_chain(pack)).items():
        shutil.copyfile(src, vault_ontology / name)
        written.append(name)
    for kind in REMOVED_KINDS:
        (vault_ontology / f"{kind}.yml").unlink(missing_ok=True)
    jobs_src = Path(str(Path(__file__).resolve().parents[2] / "bootstrap" / "jobs"))
    vault_jobs.mkdir(parents=True, exist_ok=True)
    for job in BOOTSTRAP_JOB_NAMES:
        shutil.copyfile(jobs_src / f"{job}.py", vault_jobs / f"{job}.py")
    return written


# --- reading -------------------------------------------------------------------


def _walk(vault: Path, blockers: list[str]) -> list[_File]:
    files: list[_File] = []
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault)
        if _SKIP_DIRS & set(rel.parts) or path.name.endswith(".distilled.md") or any(p.endswith(".attachments") for p in rel.parts):
            continue
        try:
            doc = frontmatter_io.read(path)
        except FrontmatterError as exc:
            blockers.append(f"{rel}: frontmatter does not parse ({exc})")
            continue
        if doc.frontmatter.get("type"):
            files.append(_File(rel=str(rel), fm=dict(doc.frontmatter), body=doc.body))
    return files


def _container(rel: str) -> str:
    """The folder of the entity a nested file sits under: ``P/decisions/x.md`` → ``P``."""
    return str(Path(rel).parent.parent)


def _stamp(f: _File) -> datetime:
    for key in ("date", "created"):
        stamp = parse_timestamp(f.fm.get(key))
        if stamp is not None:
            return stamp
    return datetime.now(UTC)


# --- the plan -------------------------------------------------------------------


@dataclass
class _Builder:
    vault: Path
    schemas: Mapping[str, EntityType]
    files: list[_File]
    plan: Plan = field(default_factory=Plan)
    #: container folder → the file of the entity that owns it.
    owners: dict[str, _File] = field(default_factory=dict)
    #: next id to mint per kind.
    minted: Counter[str] = field(default_factory=Counter)
    #: ids taken per slug-named kind, vault-wide: a slug-named kind's id is its file name.
    taken: dict[str, set[str]] = field(default_factory=dict)

    def anchor(self, f: _File) -> str:
        return f"{f.type}/{f.id}"

    def mint(self, kind: str) -> str:
        self.minted[kind] += 1
        return str(self.minted[kind])

    def free_slug(self, kind: str, folder: str, slug: str) -> str:
        """A slug no ``kind`` entity holds yet and no file in ``folder`` has (``-2``, ``-3``…)."""
        taken = self.taken.setdefault(kind, set())
        candidate, n = slug, 1
        while candidate in taken or (self.vault / folder / f"{candidate}.md").exists() or f"{folder}/{candidate}.md" in self.plan.writes:
            n += 1
            candidate = f"{slug}-{n}"
        taken.add(candidate)
        return candidate

    def write(self, rel: str, type_: str, id_: str, fm: dict[str, Any], body: str) -> None:
        render_identity(fm, schema=self.schemas[type_], type_=type_, id_=id_)
        self.plan.writes[rel] = Document(frontmatter=fm, body=body)

    def move(self, f: _File, rel: str, anchor: str) -> None:
        """``f`` now lives at ``rel`` as ``anchor`` (``type/id``)."""
        self.plan.deletes.add(f.rel)
        self.plan.moves[f.rel] = rel
        self.plan.links[self.anchor(f)] = anchor

    def keep_declared(self, type_: str, fm: dict[str, Any]) -> dict[str, Any]:
        """Keys the v2 kind does not declare move under ``extra`` (spec), the server's stay."""
        schema = self.schemas[type_]
        declared = {f.name for f in (*schema.fields, *base_fields())}
        server = {"type", "id", "created", "updated", "attachments", "projection_status", "projection"}
        extra = dict(cast("dict[str, Any]", fm.get("extra") or {}))
        out: dict[str, Any] = {}
        for key, value in fm.items():
            if key in declared or key in server:
                out[key] = value
            else:
                extra[key] = value
        if extra:
            out["extra"] = extra
        return out


def plan(vault: Path, *, pack: str = "k") -> Plan:
    """Everything a conversion of ``vault`` would do. Reads only."""
    blockers: list[str] = []
    files = _walk(vault, blockers)
    b = _Builder(vault=vault, schemas=v2_schemas(pack), files=files)
    b.plan.blockers.extend(blockers)
    for f in files:
        if Path(f.rel).name.lower() == "readme.md":
            b.owners[str(Path(f.rel).parent)] = f
    for kind in ("claim", "option", "capture"):
        b.minted[kind] = max((int(f.id) for f in files if f.type == kind and f.id.isdigit()), default=0)
    for kind in ("artifact", "signal", "register"):
        b.taken[kind] = {f.id for f in files if f.type == kind}

    for f in files:
        handler = _HANDLERS.get(f.type)
        if handler is not None:
            handler(b, f)
        elif f.type in REMOVED_KINDS:
            b.plan.blockers.append(f"{f.rel}: a {f.type} has no mapping in this conversion")
    _statements(b)
    _relink(b)
    return b.plan


def _artifact_from(b: _Builder, f: _File, doc_type: str) -> None:
    container = _container(f.rel)
    slug = Path(f.rel).stem
    new_slug = b.free_slug("artifact", f"{container}/artifacts", slug)
    rel = f"{container}/artifacts/{new_slug}.md"
    fm = {k: v for k, v in f.fm.items() if k not in {"type", "id"}}
    fm.setdefault("doc_type", doc_type)
    b.write(rel, "artifact", new_slug, b.keep_declared("artifact", fm), f.body)
    b.move(f, rel, f"artifact/{new_slug}")
    b.plan.counts[f"{f.type} → artifact"] += 1
    if new_slug != slug:
        b.plan.notes.append(f"{f.rel}: became artifact {new_slug} (the slug {slug} was taken)")


def _scoping_doc(b: _Builder, f: _File) -> None:
    _artifact_from(b, f, "scoping")


def _note(b: _Builder, f: _File) -> None:
    rel = f"Docs/{b.free_slug('artifact', 'Docs', Path(f.rel).stem)}.md"
    fm = {k: v for k, v in f.fm.items() if k not in {"type", "id"}}
    fm.setdefault("doc_type", "note")
    b.write(rel, "artifact", Path(rel).stem, b.keep_declared("artifact", fm), f.body)
    b.move(f, rel, f"artifact/{Path(rel).stem}")
    b.plan.counts["note → artifact"] += 1


def _timeline(b: _Builder, f: _File) -> None:
    lines = [ln.strip() for ln in f.body.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if all(_CREATED_ONLY.match(ln) for ln in lines):
        if (b.vault / Path(f.rel).parent / f"{Path(f.rel).stem}.attachments").is_dir():
            b.plan.blockers.append(f"{f.rel}: an empty timeline with attachments — move them first")
            return
        b.plan.deletes.add(f.rel)
        b.plan.links[b.anchor(f)] = ""
        b.plan.counts["timeline → deleted (empty)"] += 1
        return
    container = str(Path(f.rel).parent)
    rel = f"{container}/artifacts/{b.free_slug('artifact', f'{container}/artifacts', 'timeline')}.md"
    fm = {k: v for k, v in f.fm.items() if k not in {"type", "id"}}
    fm["title"] = fm.get("title") or "Timeline"
    fm["doc_type"] = "timeline"
    b.write(rel, "artifact", Path(rel).stem, b.keep_declared("artifact", fm), f.body)
    b.move(f, rel, f"artifact/{Path(rel).stem}")
    b.plan.counts["timeline → artifact (has entries)"] += 1


def _purchase_list(b: _Builder, f: _File) -> None:
    container = _container(f.rel)
    slug = b.free_slug("register", f"{container}/registers", Path(f.rel).stem)
    folder = f"{container}/registers/{slug}"
    fm = {k: v for k, v in f.fm.items() if k not in {"type", "id", "statements", "status"}}
    fm["item_kind"] = "purchase"
    if f.fm.get("status"):
        fm.setdefault("extra", {})["status"] = f.fm["status"]
    b.write(f"{folder}/README.md", "register", slug, b.keep_declared("register", fm), f.body)
    b.move(f, f"{folder}/README.md", f"register/{slug}")
    b.plan.counts["purchase_list → register"] += 1
    stamp = f.fm.get("created")
    for n, item in enumerate(_items(f), start=1):
        title = str(item.get("content") or "").strip()
        item_slug = slugify(title, max_length=48, fallback="item")
        item_fm: dict[str, Any] = {"title": title, "status": "open"}
        if item.get("link"):
            item_fm["about"] = [item["link"]]
        if stamp:
            item_fm["created"] = stamp
            item_fm["updated"] = stamp
        b.write(f"{folder}/{n:04d}-{item_slug}.md", "register_item", f"{slug}-{n}", item_fm, f"{title}\n")
        b.plan.counts["purchase line → register_item"] += 1
    f.fm.pop("statements", None)


def _dropped_file(b: _Builder, f: _File) -> None:
    id_ = b.mint("capture")
    title = str(f.fm.get("title") or Path(f.rel).stem)
    rel = f"Inbox/{id_}-{slugify(title, max_length=48, fallback='file')}.md"
    fm = {k: v for k, v in f.fm.items() if k not in {"type", "id", "status", "belongs_to", "adopted_at"}}
    fm["title"] = title
    fm.update({"subtype": "file", "source": "drop"})
    if f.fm.get("adopted_at"):
        fm["arrived_at"] = f.fm["adopted_at"]
    if f.fm.get("status") == "linked" and f.fm.get("belongs_to"):
        fm.update({"status": "absorbed", "absorbed_into": f.fm["belongs_to"]})
    else:
        fm["status"] = "new"
    b.write(rel, "capture", id_, b.keep_declared("capture", fm), f.body)
    b.move(f, rel, f"capture/{id_}")
    b.plan.counts["dropped_file → capture"] += 1


def _decision(b: _Builder, f: _File) -> None:
    status = str(f.fm.get("status") or "").strip().lower()
    if status == _PROPOSED:
        id_ = b.mint("option")
        title = str(f.fm.get("title") or f.id)
        rel = f"{_container(f.rel)}/options/{id_}-{slugify(title, max_length=48, fallback='option')}.md"
        fm = {k: v for k, v in f.fm.items() if k not in {"type", "id"}}
        fm["status"] = "proposed"
        b.write(rel, "option", id_, b.keep_declared("option", fm), f.body)
        b.move(f, rel, f"option/{id_}")
        b.plan.counts["decision (Proposed) → option"] += 1
        return
    mapped = STATUS_MAP["decision"].get(status) if status else "accepted"
    if mapped is None:
        b.plan.blockers.append(f"{f.rel}: decision status {f.fm.get('status')!r} has no v2 mapping")
        return
    if mapped == "superseded" and not f.fm.get("superseded_by"):
        b.plan.blockers.append(f"{f.rel}: superseded, but names no superseded_by — add the decision that replaced it")
    _rewrite(b, f, status=mapped)


def _signal(b: _Builder, f: _File) -> None:
    status = str(f.fm.get("status") or "").strip().lower()
    mapped = STATUS_MAP["signal"].get(status) if status else None
    if status and mapped is None:
        b.plan.blockers.append(f"{f.rel}: signal status {f.fm.get('status')!r} has no v2 mapping")
        return
    changes: dict[str, Any] = {}
    if mapped:
        changes["status"] = mapped
    if not f.fm.get("date"):
        changes["date"] = f.fm.get("created")
        b.plan.notes.append(f"{f.rel}: no date — dated by when it was recorded ({f.fm.get('created')})")
    _rewrite(b, f, **changes)


def _strengthened(b: _Builder, f: _File) -> None:
    changes: dict[str, Any] = {}
    strength = f.fm.get("strength")
    if strength is not None:
        mapped = STRENGTH_MAP.get(str(strength))
        if mapped is None:
            b.plan.blockers.append(f"{f.rel}: strength {strength!r} has no v2 mapping")
            return
        changes["strength"] = mapped
    _rewrite(b, f, **changes)


def _rewrite(b: _Builder, f: _File, **changes: Any) -> None:
    """Rewrite ``f`` in place when its kind's fields changed (statements, enum values, keys)."""
    fm = {**f.fm, **changes}
    kept = b.keep_declared(f.type, fm) if f.type in b.schemas else fm
    if kept != f.fm:
        b.plan.writes[f.rel] = Document(frontmatter=kept, body=f.body)
        b.plan.counts[f"{f.type} rewritten"] += 1


_HANDLERS = {
    "scoping_doc": _scoping_doc,
    "note": _note,
    "timeline": _timeline,
    "purchase_list": _purchase_list,
    "dropped_file": _dropped_file,
    "decision": _decision,
    "signal": _signal,
    "source": _strengthened,
    "artifact": _strengthened,
    "project": _rewrite,
    "research": _rewrite,
    "person": _rewrite,
    "company": _rewrite,
    "register": _rewrite,
    "register_item": _rewrite,
    "journal": _rewrite,
}


# --- statements -------------------------------------------------------------------


def _items(f: _File) -> list[dict[str, Any]]:
    raw = f.fm.get("statements")
    return [cast("dict[str, Any]", s) for s in cast("list[object]", raw)] if isinstance(raw, list) else []


_UNTYPED_LINK = re.compile(r"\[\[[^\]/|]+(?:\|[^\]]*)?\]\]")


def _as_text(content: str) -> str:
    """Statement text bound for a body: a ``[[…]]`` naming no entity was prose about the
    syntax, not a link — in frontmatter it was inert, in a body it would be a broken link."""
    return _UNTYPED_LINK.sub(lambda m: f"`{m.group(0)}`", content)


def _referenced(item: Mapping[str, Any]) -> bool:
    return any(item.get(k) for k in ("evidence", "attributed_to", "link"))


def _statements(b: _Builder) -> None:
    for f in b.files:
        items = _items(f)
        if not items or f.type == "purchase_list":
            continue
        rel = b.plan.moves.get(f.rel, f.rel)
        doc = b.plan.writes.get(rel) or Document(frontmatter=dict(f.fm), body=f.body)
        fm = dict(doc.frontmatter)
        fm.pop("statements", None)
        backing = "supported_by" if rel.endswith(".md") and "/options/" in rel else "based_on"
        lines: list[str] = []
        based_on: list[str] = []
        owner_link = f"[[{b.plan.links.get(b.anchor(f)) or b.anchor(f)}]]"
        for item in items:
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            if not _referenced(item):
                cited = "; ".join(str(c) for c in cast("list[object]", item.get("citations") or []))
                lines.append(f"- {_as_text(content)}" + (f" (cited: {cited})" if cited else ""))
                b.plan.counts["statement → owner body"] += 1
                continue
            link = _statement_entity(b, f, item, content, owner_link)
            if f.type == "decision" and link.startswith("[[claim/"):
                based_on.append(link)
        if lines:
            body = doc.body.rstrip("\n")
            doc_body = f"{body}\n\n## Statements\n\n" + "\n".join(lines) + "\n"
        else:
            doc_body = doc.body
        if based_on:
            fm[backing] = [*cast("list[str]", fm.get(backing) or []), *based_on]
        b.plan.writes[rel] = Document(frontmatter=fm, body=doc_body)


def _statement_entity(b: _Builder, f: _File, item: Mapping[str, Any], content: str, owner_link: str) -> str:
    """A referenced statement becomes a signal or a claim; returns the link to it."""
    owner_dir = str(Path(f.rel).parent)
    if f.type == "decision":
        home = _container(f.rel)
    elif f.type in {"project", "research"}:
        home = owner_dir
    else:
        home = ""  # person, company, signal …: the root
    about = [owner_link, *([str(item["link"])] if item.get("link") else [])]
    evidence: list[str] = []
    for raw in cast("list[object]", item.get("evidence") or []):
        target = _LINK.search(str(raw))
        # Evidence is a document or a signal; a link to anything else is what it is about.
        if target is not None and target.group(1) not in _EVIDENCE_KINDS:
            about.append(str(raw))
        else:
            evidence.append(str(raw))
    title = content if len(content) <= 160 else content[:157].rstrip() + "…"
    stamp = f.fm.get("created")
    attributed = item.get("attributed_to")
    if attributed and home and f.type != "decision":
        id_ = b.free_slug("signal", f"{home}/signals", slugify(content, max_length=48, fallback="signal"))
        slug = f"{home}/signals/{id_}.md"
        fm: dict[str, Any] = {
            "title": title,
            "date": f.fm.get("date") or stamp,
            "nature": "assertion",
            "attributed_to": attributed,
            "about": about,
        }
        if evidence:
            fm["evidence"] = evidence
        if stamp:
            fm.update({"created": stamp, "updated": stamp})
        b.write(slug, "signal", id_, fm, f"{content}\n")
        b.plan.counts["statement → signal"] += 1
        return f"[[signal/{id_}]]"
    id_ = b.mint("claim")
    folder = f"{home}/claims" if home else "Claims"
    rel = f"{folder}/{id_}-{slugify(content, max_length=48, fallback='claim')}.md"
    fm = {"title": title, "status": "supported" if evidence else "open", "about": about}
    if evidence:
        fm["evidence"] = evidence
    body = f"{content}\n"
    if attributed:
        body += f"\nAttributed to {attributed}.\n"
    if stamp:
        fm.update({"created": stamp, "updated": stamp})
    b.write(rel, "claim", id_, fm, body)
    b.plan.counts["statement → claim"] += 1
    return f"[[claim/{id_}]]"


# --- links ------------------------------------------------------------------------


def _swap(value: Any, moved: Mapping[str, str], counter: Counter[str]) -> Any:
    """``value`` with every link to a converted entity pointed at what it became."""
    if isinstance(value, str):

        def one(m: re.Match[str]) -> str:
            new = moved.get(f"{m.group(1)}/{m.group(2)}")
            if new is None:
                return m.group(0)
            counter["links rewritten"] += 1
            return f"[[{new}"

        return _LINK.sub(one, value)
    if isinstance(value, list):
        return [_swap(v, moved, counter) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {k: _swap(v, moved, counter) for k, v in cast("dict[str, object]", value).items()}
    return value


def _relink(b: _Builder) -> None:
    """Rewrite every link to a converted entity, in files written and files untouched."""
    moved = {k: v for k, v in b.plan.links.items() if v}
    if not moved:
        return
    current: dict[str, Document] = {f.rel: Document(frontmatter=dict(f.fm), body=f.body) for f in b.files if f.rel not in b.plan.deletes}
    current.update(b.plan.writes)
    for rel, doc in current.items():
        before = b.plan.counts["links rewritten"]
        fm = _swap(dict(doc.frontmatter), moved, b.plan.counts)
        body = _swap(doc.body, moved, b.plan.counts)
        if b.plan.counts["links rewritten"] != before:
            b.plan.writes[rel] = Document(frontmatter=fm, body=body)


# --- applying ---------------------------------------------------------------------


def apply(vault: Path, plan_: Plan, *, ontology_dir: Path, jobs_dir: Path, pack: str = "k") -> list[str]:
    """Install the v2 ontology and write ``plan_``. Returns every vault path it touched,
    attachment folders that moved included."""
    if plan_.blockers:
        msg = f"conversion blocked: {len(plan_.blockers)} item(s) need fixing first"
        raise ValueError(msg)
    install_ontology(ontology_dir, jobs_dir, pack)
    for old, new in sorted(plan_.moves.items()):
        src = (vault / old).parent / f"{Path(old).stem}.attachments"
        if src.is_dir():
            dst = (vault / new).parent / f"{Path(new).stem}.attachments"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, dst)
    for rel in sorted(plan_.deletes - set(plan_.writes)):
        (vault / rel).unlink(missing_ok=True)
    for rel, doc in sorted(plan_.writes.items()):
        path = vault / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        frontmatter_io.write(path, doc)
    touched = plan_.touched()
    for old, new in plan_.moves.items():
        touched |= {str(Path(old).parent / f"{Path(old).stem}.attachments"), str(Path(new).parent / f"{Path(new).stem}.attachments")}
    return sorted(touched)


__all__ = ["REMOVED_KINDS", "STATUS_MAP", "STRENGTH_MAP", "Plan", "apply", "install_ontology", "plan", "v2_schemas"]
