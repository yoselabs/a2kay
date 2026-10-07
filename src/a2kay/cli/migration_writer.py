"""Deterministic, idempotent writer: consume a manifest, upsert entities.

The expensive AI-prep half is already frozen in the manifest; this half is cheap and
replayable. Idempotency comes from two levers: **upsert keyed by ``source_path``** (a
provenance index resolves an entry to an existing entity → update in place, never a
duplicate) and **skip by ``source_hash``** (an entry whose hash already matches the
target is not rewritten). Every written entity carries ``extra.k_source`` +
``extra.source_hash`` provenance. Relations wire in a second pass, after all nodes exist, so forward
references resolve. See ``docs/design/k-migration-readiness.md`` §3.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import uri
from a2kay.core.item_merge import replacing
from a2kay.core.typed_errors import AmbiguousRefError
from a2kay.services.entity_store import item_keys
from a2kay.services.migration.manifest import DEFERRED_LINK
from a2kay.services.migration.provenance import build_index
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    import re

    from a2kay.core.schema import EntityType, FieldSpec
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.migration.manifest import Entry, Manifest


@dataclass
class WriteReport:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        return {"created": len(self.created), "updated": len(self.updated), "skipped": len(self.skipped)}


def _entity_frontmatter(entry: Entry) -> dict[str, Any]:
    """The entry's frontmatter (minus the create-only ``slug``) plus provenance.

    Stamps ``k_source`` (the name migration-runbook D10 uses) and ``source_hash`` under
    ``extra``: provenance is migration data no kind declares (strict-kind-fields), and
    nothing reads it for meaning.
    """
    fm = {k: v for k, v in entry.frontmatter.items() if k != "slug"}
    extra = dict(fm.get("extra") or {})
    extra["k_source"] = entry.source_path
    extra["source_hash"] = entry.source_hash
    fm["extra"] = extra
    return fm


#: Keys a migrated frontmatter may carry that the server writes itself; ``created`` is
#: carried as the create's provenance seed, the rest are dropped.
_SERVER_KEYS = frozenset({"type", "id", "parent", "created", "updated", "attachments", "projection_status", "projection"})


def _split(fm: Mapping[str, Any]) -> tuple[str, dict[str, Any], str | None]:
    """``(title, fields, created)`` from a migrated frontmatter."""
    title = fm.get("title")
    created = fm.get("created")
    fields = {k: v for k, v in fm.items() if k not in _SERVER_KEYS and k != "title"}
    return (str(title) if title else ""), fields, (str(created) if created else None)


def stamped(frontmatter: Mapping[str, Any], key: str) -> Any:
    """A provenance value, from ``extra``."""
    extra = frontmatter.get("extra")
    return extra.get(key) if isinstance(extra, Mapping) else None


def _replacing_lists(current: Mapping[str, Any], fm: dict[str, Any], schema: EntityType | None) -> dict[str, Any]:
    """``fm`` with every inline-item list sent so it replaces the stored one.

    ``update`` merges such lists by key (update-merges-items); a re-migration owns the
    whole list, so a statement dropped from the source is dropped here too.
    """
    if schema is None:
        return fm
    out = dict(fm)
    for name, key in item_keys(schema).items():
        stored = current.get(name)
        if isinstance(out.get(name), list) and isinstance(stored, list):
            out[name] = replacing(stored, out[name], key=key)
    return out


def _one_entity_for(source_path: str, index: dict[str, list[str]]) -> str | None:
    """The single entity migrated from ``source_path``, or ``None`` if it is new.

    Never guesses. The writer has always been one entry in, one entity out — it has
    never split a file — but an earlier hand pass did, so six K sources carry more than
    one entity and the source path alone cannot say which of them an entry means.
    Picking one is what silently updated the wrong file. Making the source unique is
    not the answer either: ``k_source`` is provenance, and a register of rows genuinely
    IS one source and many entities.

    :func:`_refuse_ambiguous_sources` has already run, so reaching the raise here means
    an index that changed under the writer mid-run.
    """
    uris = index.get(source_path) or []
    if len(uris) <= 1:
        return uris[0] if uris else None
    raise _ambiguous(source_path, uris)


def _ambiguous(source_path: str, uris: list[str]) -> AmbiguousRefError:
    msg = f"{source_path} was migrated into {len(uris)} entities; an entry cannot name which"
    candidates = [{"ref": f"{(t := uri.parse(u)).type}/{t.id}", "title": None} for u in uris]
    return AmbiguousRefError(
        msg,
        hint="address those entities directly, or narrow the manifest entry to one of them",
        details={"argument": "source", "text": source_path, "candidates": candidates},
    )


def _refuse_ambiguous_sources(entries: list[Entry], index: dict[str, list[str]]) -> None:
    """Check every source the run will touch BEFORE it writes anything.

    Up front rather than per entry, so an ambiguous source in entry 40 does not leave
    entries 1..39 committed — and so a ``dry_run`` finds it, which is what a dry run is
    for. Relation targets are checked too: they resolve through the same index, and a
    relation pointing at a fanned-out source would otherwise wire a list of uris into a
    field expecting one.
    """
    for entry in entries:
        for source in (entry.source_path, *(str(rel["target"]) for rel in entry.relations if rel.get("target"))):
            uris = index.get(source) or []
            if len(uris) > 1:
                raise _ambiguous(source, uris)


def _early(entry: Entry, schema: EntityType | None) -> set[str]:
    """Relations ``entry`` cannot be created without: a required field, or one a kind
    condition its own values switch on (``status: superseded`` needs ``superseded_by``).

    The rest of its relations wait for the pass after every entity exists; these are
    written at create, so their targets are created first.
    """
    if schema is None or not entry.relations:
        return set()
    related = {r["name"] for r in entry.relations}
    needed = {f.name for f in schema.fields if f.required}
    for condition in schema.conditions:
        if condition.holds(entry.frontmatter):
            needed |= set(condition.require) | set(condition.require_one_of)
    return related & needed


def _dependencies_first(entries: list[Entry], schemas: Mapping[str, EntityType]) -> list[Entry]:
    """``entries`` reordered so each comes after its parent and its early relations' targets.

    Stable otherwise: the manifest's own order is kept wherever nothing forces a move. A
    target outside the manifest (an entity already in the vault) imposes no order, and a
    cycle is broken where it closes.
    """
    by_source = {e.source_path: e for e in entries}
    ordered: list[Entry] = []
    placed: set[str] = set()

    def place(entry: Entry, chain: tuple[str, ...]) -> None:
        if entry.source_path in placed:
            return
        early = _early(entry, schemas.get(entry.target_kind))
        needs = [entry.parent_source or "", *(r["target"] for r in entry.relations if r["name"] in early)]
        for source in needs:
            first = by_source.get(source)
            if first is not None and first.source_path not in chain and first.source_path != entry.source_path:
                place(first, (*chain, entry.source_path))
        placed.add(entry.source_path)
        ordered.append(entry)

    for entry in entries:
        place(entry, ())
    return ordered


def _early_links(entry: Entry, schema: EntityType | None, resolved: dict[str, str | None], index: dict[str, list[str]]) -> dict[str, Any]:
    """The early relations of ``entry`` as link fields, for its create."""
    early = _early(entry, schema)
    if schema is None or not early:
        return {}
    fields = {f.name: f for f in schema.fields}
    links: dict[str, list[str]] = {}
    for rel in entry.relations:
        if rel["name"] not in early:
            continue
        target = resolved.get(rel["target"]) or _one_entity_for(str(rel["target"]), index)
        if target is not None:
            t = uri.parse(target)
            links.setdefault(rel["name"], []).append(f"[[{t.type}/{t.id}]]")
    return {name: (values if name in fields and fields[name].is_list else values[0]) for name, values in links.items()}


async def write_manifest(
    manifest: Manifest,
    entity_router: EntityRouter,
    vault: Path,
    schemas: Mapping[str, EntityType],
    *,
    dry_run: bool = False,
) -> WriteReport:
    """Apply the manifest to the vault; return a create/update/skip report.

    Fail-fast per entry: an exception on entry N leaves 0..N-1 committed and
    propagates. Re-running skips the already-written entries (their ``source_hash``
    matches) and retries from the failure — the run is resumable off the same manifest.
    """
    index = build_index(vault, schemas)
    report = WriteReport()
    resolved: dict[str, str | None] = {}  # source_path -> uri (existing or newly created)
    needs_relations: list[Entry] = []

    header = manifest.read_header()
    source_root = Path(header.source_root) if header is not None and header.source_root else None
    entries = _dependencies_first([e for e in manifest.read_entries() if e.action != "skip"], schemas)
    _refuse_ambiguous_sources(entries, index)
    for entry in entries:
        existing = _one_entity_for(entry.source_path, index)
        if existing is not None:
            resolved[entry.source_path] = existing
            parsed = uri.parse(existing)
            current = await entity_router.read(ref=f"{parsed.type}/{parsed.id}", section="*")  # extra holds the stamp
            if stamped(current.fields, "source_hash") == entry.source_hash:
                report.skipped.append(entry.source_path)
                continue
            report.updated.append(entry.source_path)
            if not dry_run:
                title, fields, _created = _split(_entity_frontmatter(entry))
                await entity_router.update(
                    ref=current.ref,
                    version=current.meta.version,
                    title=title or None,
                    fields=_replacing_lists(current.fields, fields, schemas.get(parsed.type)),
                    body=entry.clean_body,
                )
        else:
            report.created.append(entry.source_path)
            if dry_run:
                resolved[entry.source_path] = None
            else:
                slug = entry.frontmatter.get("slug")
                parent = None
                if entry.parent_source:
                    parent_uri = resolved.get(entry.parent_source) or _one_entity_for(entry.parent_source, index)
                    if parent_uri is not None:
                        ref = uri.parse(parent_uri)
                        parent = f"{ref.type}/{ref.id}"
                title, fields, created = _split(_entity_frontmatter(entry))
                kind = schemas.get(entry.target_kind)
                # A slug-named kind is named by its id; the manifest's `slug` is that id.
                slug_named = kind is not None and not ({"id", "n"} & set(kind.placement.placeholders))
                res = await entity_router.create(
                    type_=entry.target_kind,
                    id_=entry.id or (str(slug) if slug and slug_named else None),
                    title=title,
                    parent=parent,
                    fields={**fields, **_early_links(entry, kind, resolved, index)},
                    body=entry.clean_body,
                    attach=Attach(local_file=str(source_root / entry.attachment)) if entry.attachment and source_root else None,
                    created=created,
                )
                resolved[entry.source_path] = str(uri.parse_anchor(res.ref))
        if entry.relations:
            needs_relations.append(entry)

    if not dry_run:
        await _wire_relations(needs_relations, resolved, index, entity_router, schemas)
        await _resolve_deferred_links(entries, resolved, index, entity_router)
    return report


async def _resolve_deferred_links(
    entries: list[Entry], resolved: dict[str, str | None], index: dict[str, list[str]], entity_router: EntityRouter
) -> None:
    """Last pass: a body link to another entry of the run becomes ``[[type/id|name]]``.

    Reads the stored body rather than trusting this run's creates, so a resumed run (whose
    earlier creates are now skips) still finishes the links. A target that never came to
    exist becomes code text, as prep does for any link it cannot place.
    """
    for entry in entries:
        if not DEFERRED_LINK.search(entry.clean_body):
            continue
        self_uri = resolved.get(entry.source_path) or _one_entity_for(entry.source_path, index)
        if self_uri is None:
            continue
        ref = uri.parse(self_uri)
        current = await entity_router.read(ref=f"{ref.type}/{ref.id}", section="*")
        if not DEFERRED_LINK.search(current.body):
            continue

        def swap(match: re.Match[str]) -> str:
            target = resolved.get(match.group(1)) or _one_entity_for(match.group(1), index)
            if target is None:
                return f"`{match.group(2)}`"
            t = uri.parse(target)
            return f"[[{t.type}/{t.id}|{match.group(2)}]]"

        body = DEFERRED_LINK.sub(swap, current.body)
        await entity_router.update(ref=current.ref, version=current.meta.version, body=body)


async def _wire_relations(
    entries: list[Entry],
    resolved: dict[str, str | None],
    index: dict[str, list[str]],
    entity_router: EntityRouter,
    schemas: Mapping[str, EntityType],
) -> None:
    """Second pass: resolve each entry's relation targets (by source_path) and write
    them onto the entity as ``[[type/id]]`` links. Runs after all nodes exist so
    forward refs resolve. A relation is a link field of the kind; its declared type
    decides one link or a list."""
    for entry in entries:
        self_uri = resolved.get(entry.source_path)
        if not self_uri:
            continue
        parsed = uri.parse(self_uri)
        rel_fm: dict[str, list[str]] = {}
        for rel in entry.relations:
            target = resolved.get(rel["target"]) or _one_entity_for(str(rel["target"]), index)
            if target is None:
                continue
            target_ref = uri.parse(target)
            rel_fm.setdefault(rel["name"], []).append(f"[[{target_ref.type}/{target_ref.id}]]")
        fields: dict[str, FieldSpec] = {f.name: f for f in schemas[parsed.type].fields} if parsed.type in schemas else {}
        collapsed: dict[str, Any] = {
            name: (links if name in fields and fields[name].is_list else links[0]) for name, links in rel_fm.items()
        }
        if collapsed:
            current = await entity_router.read(ref=f"{parsed.type}/{parsed.id}")
            await entity_router.update(ref=current.ref, version=current.meta.version, fields=collapsed)


__all__ = ["WriteReport", "write_manifest"]
