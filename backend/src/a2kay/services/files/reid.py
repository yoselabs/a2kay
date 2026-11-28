"""Rename entity ids across a vault: move the files, rewrite every reference, retire the old id.

``a2kay admin reid`` is the owner's tool; this is its engine. Offline and file-level: no graph,
no server, no version control (the server owns history; stop it first). The ids change in one
pass over the vault, each file read once, so a map of thousands of ids over thousands of files
is a matter of seconds.

A **plan** (:func:`plan_reid`) reads, decides, refuses, and writes nothing. The **apply**
(:func:`apply_reid`) writes the rewritten texts at the files' old paths, then moves, then writes
the retired-ids ledger. An interrupted apply is repaired from the owner's history and run again;
a finished one run twice changes nothing the second time (a pair whose old id is gone and whose
new id is live is reported as done).

What a rename touches, per pair ``type/old -> type/new``:

- the entity's file, at the path its kind's ``file_pattern`` gives the new id (a container
  carries its folder and children; a leaf carries its ``<stem>.attachments`` folder);
- ``id:`` in its frontmatter: updated where present, written where the new path alone would not
  say the id;
- every ``[[type/old]]``, ``[[type/old|label]]``, ``[[type/old#section]]`` in any note (a padded
  ``036`` and an unpadded ``36`` are one id), whether in the body, a frontmatter link field or
  a string inside ``extra``; a label that spelled the old id spells the new one; a frontmatter
  value that is exactly ``type/old``; a ``kay://entity/type/old`` address; the ``root``
  setting of ``.a2kay/config.yml``;
- ``.a2kay/retired-ids.json`` (the same rule as a delete), so the old id is never given out again;
- the entity's aliases gain the old id only when some note links it bare (``[[old]]``).

Only the id changes, never the kind: a pair that names two types is refused.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from any_markdown import Markdown, WikiLink
from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core import frontmatter_io, vault_paths
from a2kay.core.attachments import attachments_dir
from a2kay.core.file_pattern import PatternError
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import EntityURI, canonical_id
from a2kay.core.vault_config import VaultConfig, config_path
from a2kay.services.files.identity import identify
from a2kay.services.files.placement import RETIRED_IDS, EntityPlacement, read_retired, retire_id, write_retired

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType

#: The settings of ``.a2kay/config.yml`` that hold an entity reference.
_REF_SETTINGS = ("root",)

_FRONT = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
#: Any wikilink: its target (up to a pipe or a section), then the rest (``|label``, ``\|label``, ``#section|label``).
_LINK = re.compile(r"\[\[(?P<target>[^\[\]|#\n\\]*?)(?P<rest>(?:\\?\||#)[^\[\]]*)?\]\]")
_LABEL = re.compile(r"^(?P<head>[^|]*?)(?P<pipe>\\?\|)(?P<label>.*)$", re.DOTALL)
#: A frontmatter or config value that is exactly one ``type/id`` (quoted or not).
_BARE_VALUE = re.compile(
    r"^(?P<pre>[ \t]*(?:-[ \t]+|[\w.-]+:[ \t]+))(?P<q>['\"]?)(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9._-]+)(?P=q)"
    r"(?P<post>[ \t]*(?:#.*)?)$",
    re.MULTILINE,
)
_URI = re.compile(r"kay://entity/(?P<type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9_](?:[A-Za-z0-9._-]*[A-Za-z0-9_])?)")

_SAFE = YAML(typ="safe")


@dataclass(frozen=True)
class Move:
    """One thing that changes place: an entity's file (or its folder), or its attachments folder."""

    old: str
    new: str
    what: str = "file"


@dataclass
class ReidPlan:
    """What a rename pass will do, decided and checked, nothing written yet."""

    #: ``type/old -> type/new``, the pairs that will be renamed (canonical ids).
    renames: dict[str, str] = field(default_factory=dict)
    #: Pairs whose old id is gone and whose new id is live: a previous run did them.
    done: list[str] = field(default_factory=list)
    moves: list[Move] = field(default_factory=list)
    #: Vault-relative file -> how many references in it change (its path before the moves).
    rewrites: dict[str, int] = field(default_factory=dict)
    #: ``type/new`` -> the old ids it takes as aliases, because a note links them bare.
    aliases: dict[str, list[str]] = field(default_factory=dict)
    #: File text to write, by vault-relative path before the moves.
    texts: dict[str, str] = field(default_factory=dict)
    retired: dict[str, int | list[str]] | None = None
    #: ``(type/old, its file before the move, its file after, type/new)`` for each rename.
    entities: list[tuple[str, str, str, str]] = field(default_factory=list)

    @property
    def changes_anything(self) -> bool:
        return bool(self.renames or self.texts)

    def report(self) -> list[str]:
        """The plan as lines a person reads: renames, moves, rewrite counts, aliases, retirements."""
        lines = [f"{len(self.renames)} id(s) to rename, {len(self.done)} already done"]
        lines += [f"rename {old} -> {new}" for old, new in sorted(self.renames.items())]
        lines += [f"move {m.old} -> {m.new}" + ("" if m.what == "file" else f" ({m.what})") for m in self.moves]
        lines += [
            f"rewrite {rel}: {count} reference(s)" if count else f"rewrite {rel}: its own id and aliases"
            for rel, count in sorted(self.rewrites.items())
        ]
        lines += [f"alias {ref}: {', '.join(olds)} (linked bare)" for ref, olds in sorted(self.aliases.items())]
        if self.retired is not None:
            lines.append(f"retire {len(self.renames)} old id(s) in {RETIRED_IDS}")
        return lines


@dataclass
class _Found:
    """An entity file as the scan saw it."""

    rel: str
    type: str
    id: str
    captures: dict[str, str]
    title: str | None
    has_fm_id: bool
    aliases: list[str]


@dataclass
class _Vault:
    """What one scan saw: every note's text, every entity, and the kinds that place them."""

    root: Path
    schemas: Mapping[str, EntityType]
    texts: dict[str, str]
    found: dict[str, _Found]


# --- plan -------------------------------------------------------------------


def plan_reid(vault: Path, schemas: Mapping[str, EntityType], pairs: Mapping[str, str]) -> ReidPlan:
    """The rename of every ``type/old: type/new`` in ``pairs``, or an ``InvalidArgumentError`` naming every refusal.

    Reads each note once and writes nothing. All refusals are raised together, before anything
    could change: a bad id grammar, a type change, an unknown or missing entity, a new id that is
    live or retired, two pairs to one id, two files at one path.
    """
    problems: list[str] = []
    wanted = _parse_pairs(pairs, schemas, problems)
    seen = _scan(vault, schemas)
    retired = read_retired(vault)
    plan = ReidPlan()
    for pair in wanted:
        _decide(plan, seen, retired, pair, problems)
    problems += _duplicates(plan.renames)
    if problems:
        raise _refused(problems)
    if not plan.renames:
        return plan
    _rewrite(seen, plan, problems)
    _place(seen, plan, problems)
    _retire(plan, schemas, retired)
    if problems:
        raise _refused(problems)
    return plan


def _decide(
    plan: ReidPlan,
    seen: _Vault,
    retired: Mapping[str, int | list[str]],
    pair: tuple[EntityURI, EntityURI],
    problems: list[str],
) -> None:
    """Sort one pair: to rename, already done by an earlier run, or refused."""
    old, new = pair
    old_key, new_key = f"{old.type}/{old.id}", f"{new.type}/{new.id}"
    if old_key == new_key:
        return
    if old_key not in seen.found:
        if new_key in seen.found:
            plan.done.append(f"{old_key} -> {new_key}")
        else:
            problems.append(f"{old_key}: no such entity in the vault")
    elif new_key in seen.found:
        problems.append(f"{new_key}: already a live entity, cannot become the id of {old_key}")
    elif isinstance(held := retired.get(new.type), list) and new.id in held:
        problems.append(f"{new_key}: a retired id (a deleted or renamed entity held it), cannot be given out again")
    else:
        plan.renames[old_key] = new_key


def _refused(problems: list[str]) -> InvalidArgumentError:
    msg = "reid refused, nothing changed: " + "; ".join(problems)
    return InvalidArgumentError(msg, details={"argument": "map", "problems": problems})


def _parse_pairs(pairs: Mapping[str, str], schemas: Mapping[str, EntityType], problems: list[str]) -> list[tuple[EntityURI, EntityURI]]:
    out: list[tuple[EntityURI, EntityURI]] = []
    seen_old: set[str] = set()
    for old_text, new_text in pairs.items():
        try:
            old, new = _anchor(old_text), _anchor(new_text)
        except InvalidArgumentError:
            problems.append(f"{old_text} -> {new_text}: not a type/id pair in the id grammar (letters, digits, '.', '_', '-')")
            continue
        if old.type != new.type:
            problems.append(f"{old_text} -> {new_text}: a rename keeps the kind (retyping is not supported)")
        elif old.type not in schemas:
            problems.append(f"{old_text}: no such kind {old.type!r}")
        elif f"{old.type}/{old.id}" in seen_old:
            problems.append(f"{old_text}: named twice")
        else:
            seen_old.add(f"{old.type}/{old.id}")
            out.append((old, new))
    return out


def _anchor(text: str) -> EntityURI:
    type_, sep, id_ = text.strip().partition("/")
    if not sep:
        raise InvalidArgumentError(text)
    return EntityURI(type=type_, id=id_)


def _duplicates(renames: Mapping[str, str]) -> list[str]:
    taken: dict[str, str] = {}
    out: list[str] = []
    for old, new in renames.items():
        if new in taken:
            out.append(f"{new}: the target of both {taken[new]} and {old}")
        taken[new] = old
    return out


def _front_text(text: str) -> str:
    """The YAML between the opening and closing fence, or empty when the note has none."""
    match = _FRONT.match(text)
    if match is None:
        return ""
    return match.group(0).split("\n", 1)[1].rsplit("\n---", 1)[0]


def _scan(vault: Path, schemas: Mapping[str, EntityType]) -> _Vault:
    """Every note's text and every entity found, each file read once."""
    seen = _Vault(root=vault, schemas=schemas, texts={}, found={})
    for folder, dirs, names in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            if not name.endswith(".md"):
                continue
            path = Path(folder) / name
            rel = path.relative_to(vault).as_posix()
            try:
                with path.open(encoding="utf-8", newline="") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            seen.texts[rel] = text
            entity = _entity_in(rel, text, schemas) if vault_paths.is_indexable(rel) else None
            if entity is not None:
                seen.found[f"{entity.type}/{entity.id}"] = entity
    return seen


def _entity_in(rel: str, text: str, schemas: Mapping[str, EntityType]) -> _Found | None:
    front_text = _front_text(text)
    front: dict[str, Any] = {}
    if front_text.strip():
        try:
            loaded = _SAFE.load(front_text)
        except YAMLError:
            loaded = None
        front = cast("dict[str, Any]", loaded) if isinstance(loaded, dict) else {}
    try:
        who = identify(rel, front, schemas)
    except InvalidArgumentError:
        return None
    if who is None:
        return None
    title, aliases = front.get("title"), front.get("aliases")
    return _Found(
        rel=rel,
        type=who.type,
        id=who.id,
        captures=who.captures,
        title=title if isinstance(title, str) else None,
        has_fm_id="id" in front,
        aliases=[str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else [],
    )


# --- the rewrite --------------------------------------------------------------


class _Rewriter:
    """The spellings of a reference, rewritten for every renamed id, counting what it changed."""

    def __init__(self, renames: Mapping[str, str]) -> None:
        self._new_of = {(old.split("/", 1)[0], old.split("/", 1)[1]): new.split("/", 1)[1] for old, new in renames.items()}
        self._bare_olds: dict[str, list[str]] = {}
        for old in renames:
            self._bare_olds.setdefault(old.split("/", 1)[1], []).append(old)
        #: Old ids some note links without a type (``[[old]]``).
        self.bare_hit: set[str] = set()
        self.count = 0

    def new_id(self, type_: str, id_: str) -> str | None:
        """The id ``type_/id_`` is renamed to, or ``None`` when it is not."""
        return self._new_of.get((type_.strip(), canonical_id(id_.strip())))

    def text(self, text: str) -> tuple[str, int]:
        """``text`` with every reference rewritten, and how many that was."""
        self.count = 0
        head = _FRONT.match(text)
        cut = 0 if head is None else head.end()
        front = _LINK.sub(self._link, text[:cut]) if "[[" in text[:cut] else text[:cut]
        front = _URI.sub(self._uri, self.values(front)) if front else front
        return front + self._body(text[cut:]), self.count

    def _body(self, body: str) -> str:
        """``body`` with its real links and addresses rewritten; a code span or fence documents the syntax, so it stays."""
        if "kay://entity/" in body:
            doc = Markdown(body)
            body = _URI.sub(lambda m: m[0] if doc.is_code(m.start()) else self._uri(m), body)
        if "[[" not in body:
            return body
        return Markdown(body).replace_wikilinks(self._wikilink).text

    def _wikilink(self, link: WikiLink) -> str:
        match = _LINK.fullmatch(link.text)
        return link.text if match is None else self._link(match)

    def values(self, text: str) -> str:
        """``text`` with each line whose whole value is a renamed ``type/id`` rewritten."""
        return _BARE_VALUE.sub(self._value, text)

    def _link(self, match: re.Match[str]) -> str:
        target = match["target"].strip()
        if "/" not in target:
            self.bare_hit.update(self._bare_olds.get(canonical_id(target), ()))
            return match[0]
        type_, _, id_ = target.partition("/")
        renamed = self.new_id(type_, id_)
        if renamed is None:
            return match[0]
        self.count += 1
        return f"[[{type_.strip()}/{renamed}{_relabel(match['rest'] or '', type_.strip(), id_.strip(), renamed)}]]"

    def _value(self, match: re.Match[str]) -> str:
        renamed = self.new_id(match["type"], match["id"])
        if renamed is None:
            return match[0]
        self.count += 1
        return f"{match['pre']}{match['q']}{match['type']}/{renamed}{match['q']}{match['post']}"

    def _uri(self, match: re.Match[str]) -> str:
        renamed = self.new_id(match["type"], match["id"])
        if renamed is None:
            return match[0]
        self.count += 1
        return f"kay://entity/{match['type']}/{renamed}"


def _rewrite(seen: _Vault, plan: ReidPlan, problems: list[str]) -> None:
    """Rewrite every reference in every note, in one pass; collect the aliases a bare link asks for."""
    rewriter = _Rewriter(plan.renames)
    for rel, text in seen.texts.items():
        out, count = rewriter.text(text)
        if out != text:
            plan.texts[rel] = out
            plan.rewrites[rel] = count
    plan.aliases = {plan.renames[old]: [old.split("/", 1)[1]] for old in sorted(rewriter.bare_hit)}
    _rewrite_config(seen.root, plan, rewriter, problems)


def _relabel(rest: str, type_: str, old_id: str, new_id: str) -> str:
    """The ``#section`` and ``|label`` after a rewritten target; a label that spelled the old id spells the new one."""
    if not rest:
        return ""
    match = _LABEL.match(rest)
    if match is None:
        return rest
    label = match["label"].strip()
    if label == f"{type_}/{old_id}":
        replacement = f"{type_}/{new_id}"
    elif label == old_id or canonical_id(label) == canonical_id(old_id):
        replacement = new_id
    else:
        replacement = _retoken(match["label"], type_, old_id, new_id)
        if replacement == match["label"]:
            return rest
        return f"{match['head']}{match['pipe']}{replacement}"
    return f"{match['head']}{match['pipe']}{replacement}"


def _retoken(label: str, type_: str, old_id: str, new_id: str) -> str:
    """``label`` with the old id swapped for the new one wherever it stands as a whole token.

    ``type/old`` always counts. A bare ``old`` counts only when the id is not all digits: a
    number in prose ("step 3") is far likelier a number than a reference to ``project/3``.
    """
    bare_ok = not old_id.isdigit()
    token = re.compile(rf"(?<![\w./-])(?:(?P<type>{re.escape(type_)})/)?(?P<id>[A-Za-z0-9_](?:[\w.-]*[A-Za-z0-9_])?)(?![\w-])")

    def swap(m: re.Match[str]) -> str:
        if canonical_id(m["id"]) != canonical_id(old_id) or (m["type"] is None and not bare_ok):
            return m[0]
        return f"{type_}/{new_id}" if m["type"] else new_id

    return token.sub(swap, label)


def _rewrite_config(vault: Path, plan: ReidPlan, rewriter: _Rewriter, problems: list[str]) -> None:
    path = config_path(vault)
    if not path.is_file():
        return
    rel = path.relative_to(vault).as_posix()
    text = path.read_text(encoding="utf-8")
    rewriter.count = 0
    out = rewriter.values(text)
    if out == text:
        return
    try:
        raw = cast("dict[str, Any]", _SAFE.load(StringIO(out)) or {})
        VaultConfig.model_validate({k: raw[k] for k in _REF_SETTINGS if k in raw})
    except (YAMLError, ValidationError) as exc:
        problems.append(f"{rel}: the renamed id would make the settings invalid ({exc})")
        return
    plan.texts[rel] = out
    plan.rewrites[rel] = rewriter.count


# --- where the files go -------------------------------------------------------


def _place(seen: _Vault, plan: ReidPlan, problems: list[str]) -> None:
    """The new path of every renamed entity, the moves to get there, and the frontmatter edits."""
    folder_moves: list[tuple[str, str]] = []
    new_paths: dict[str, str] = {}
    for old_key, new_key in sorted(plan.renames.items(), key=lambda pair: seen.found[pair[0]].rel.count("/")):
        entity = seen.found[old_key]
        schema = seen.schemas[entity.type]
        try:
            new_rel = schema.placement.path_for(_args_for(entity, schema, new_key, folder_moves))
        except PatternError as exc:
            problems.append(f"{new_key}: {schema.name} is placed at {schema.placement.pattern}; {exc}")
            continue
        new_paths[old_key] = new_rel
        _record_moves(seen.root, plan, (entity, schema), new_rel, folder_moves)
        plan.entities.append((old_key, entity.rel, new_rel, new_key))
    _check_paths(seen, folder_moves, new_paths, problems)
    _edit_entities(seen, plan, new_paths)


def _args_for(entity: _Found, schema: EntityType, new_key: str, folder_moves: list[tuple[str, str]]) -> dict[str, Any]:
    """The placeholders the renamed entity's file name is built from (as a create would build them)."""
    parent = entity.captures.get("parent_path")
    args = EntityPlacement.fill_args(
        schema,
        id_=new_key.split("/", 1)[1],
        title=entity.title,
        parent_path=None if parent is None else _substitute(folder_moves, parent),
    )
    # A month folder fixed at create (ADR 0055) stays the one the file is in; a dated id names its own.
    for key in ("yyyy", "mm"):
        if key in entity.captures:
            args.setdefault(key, entity.captures[key])
    return args


def _record_moves(
    vault: Path,
    plan: ReidPlan,
    who: tuple[_Found, EntityType],
    new_rel: str,
    folder_moves: list[tuple[str, str]],
) -> None:
    """What moves for one rename: its folder (a container, children and all), or its file and attachments folder."""
    entity, schema = who
    old_dir, old_name = entity.rel.rsplit("/", 1)
    new_dir, new_name = new_rel.rsplit("/", 1)
    if schema.placement.is_container:
        if old_dir != new_dir:
            folder_moves.append((old_dir, new_dir))
            plan.moves.append(Move(old_dir, new_dir, "folder"))
        if old_name != new_name:
            plan.moves.append(Move(entity.rel, new_rel))
        return
    if entity.rel != new_rel:
        plan.moves.append(Move(entity.rel, new_rel))
    old_att, new_att = attachments_dir(vault / entity.rel), attachments_dir(vault / new_rel)
    if old_att.is_dir() and old_att != new_att:
        plan.moves.append(Move(old_att.relative_to(vault).as_posix(), new_att.relative_to(vault).as_posix(), "attachments"))


def _substitute(moves: list[tuple[str, str]], path: str) -> str:
    """``path`` with the longest moved folder it sits in replaced by where that folder went."""
    best = ""
    for old, _new in moves:
        if (path == old or path.startswith(old + "/")) and len(old) > len(best):
            best = old
    if not best:
        return path
    return next(new for old, new in moves if old == best) + path[len(best) :]


def _check_paths(seen: _Vault, folder_moves: list[tuple[str, str]], new_paths: Mapping[str, str], problems: list[str]) -> None:
    """Refuse two notes ending at one path."""
    renamed_at = {seen.found[old].rel: rel for old, rel in new_paths.items()}
    finals: dict[str, str] = {}
    for rel in seen.texts:
        final = renamed_at.get(rel) or _substitute(folder_moves, rel)
        if final in finals:
            problems.append(f"{final}: both {finals[final]} and {rel} would end up here")
        finals[final] = rel


def _edit_entities(seen: _Vault, plan: ReidPlan, new_paths: Mapping[str, str]) -> None:
    """The frontmatter of each renamed entity: its ``id``, and the old id as an alias when a note links it bare."""
    for old_key, new_key in plan.renames.items():
        entity = seen.found[old_key]
        text = plan.texts.get(entity.rel, seen.texts[entity.rel])
        new_id = new_key.split("/", 1)[1]
        new_rel = new_paths.get(old_key)
        carried = new_rel is not None and _identified(new_rel, seen.schemas) == (entity.type, new_id)
        alias = next(iter(plan.aliases.get(new_key, [])), None)
        if alias in entity.aliases:
            alias = None
        if entity.has_fm_id or not carried or alias is not None:
            edited = _edit_front(text, new_id, set_id=entity.has_fm_id or not carried, alias=alias)
            if edited != text:
                plan.texts[entity.rel] = edited
                plan.rewrites.setdefault(entity.rel, 0)


def _identified(rel: str, schemas: Mapping[str, EntityType]) -> tuple[str, str] | None:
    try:
        who = identify(rel, {}, schemas)
    except InvalidArgumentError:
        return None
    return None if who is None else (who.type, who.id)


def _edit_front(text: str, new_id: str, *, set_id: bool, alias: str | None) -> str:
    doc = frontmatter_io.parse(text)
    front = doc.frontmatter
    if set_id:
        front["id"] = int(new_id) if isinstance(front.get("id"), int) and new_id.isdigit() else new_id
    if alias is not None:
        aliases = front.get("aliases")
        if isinstance(aliases, list):
            cast("list[object]", aliases).append(alias)
        else:
            front["aliases"] = [alias]
    return frontmatter_io.dump(doc)


def _retire(plan: ReidPlan, schemas: Mapping[str, EntityType], retired: dict[str, int | list[str]]) -> None:
    changed = False
    for old in plan.renames:
        type_, _, id_ = old.partition("/")
        changed |= retire_id(retired, type_, id_, numeric=schemas[type_].id.type == "number")
    plan.retired = retired if changed else None


# --- apply --------------------------------------------------------------------


def apply_reid(vault: Path, plan: ReidPlan, schemas: Mapping[str, EntityType]) -> None:
    """Write ``plan``: the rewritten texts first, then the moves top-down, then the retired ids."""
    for rel, text in plan.texts.items():
        _write(vault / rel, text)
    done: list[tuple[str, str]] = []
    for old_key, old_rel, new_rel, _new_key in sorted(plan.entities, key=lambda e: e[1].count("/")):
        schema = schemas[old_key.split("/", 1)[0]]
        src = _substitute(done, old_rel)
        EntityPlacement.relocate(schema, vault / src, vault / new_rel)
        if schema.placement.is_container:
            done.append((old_rel.rsplit("/", 1)[0], new_rel.rsplit("/", 1)[0]))
            landed = f"{new_rel.rsplit('/', 1)[0]}/{src.rsplit('/', 1)[1]}"
            if landed != new_rel and (vault / landed).is_file():
                (vault / landed).replace(vault / new_rel)
        else:
            done.append((old_rel, new_rel))
    for move in plan.moves:
        if move.what == "attachments":
            src_dir, dst_dir = vault / _substitute(done, move.old), vault / move.new
            if src_dir.is_dir() and src_dir != dst_dir:
                dst_dir.parent.mkdir(parents=True, exist_ok=True)
                src_dir.replace(dst_dir)
    if plan.retired is not None:
        write_retired(vault, plan.retired)
    os.sync()  # one flush for the whole pass; a fsync per file made thousands of files take minutes


def _write(path: Path, text: str) -> None:
    """``text`` over ``path`` by temp file and rename, bytes exactly as given (line endings kept)."""
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


__all__ = ["Move", "ReidPlan", "apply_reid", "plan_reid"]
