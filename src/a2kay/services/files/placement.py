"""Where an entity's bytes go — a type's :class:`VaultPlacement`, against a real vault.

Internal to :class:`~a2kay.services.entity_store.EntityStore`; not part of its interface.
Nothing above the store calls this, and nothing above the store holds a ``Path``.

Three jobs that all reduce to the same one — turning `(type, id)` plus a caller's
arguments into a location:

- **args** — filling a pattern's placeholders (`{id}`, `{slug}`, `{parent_path}`,
  `{yyyy}/{mm}`), including the date-derived ones a journal-shaped id implies.
- **resolution** — pattern → path, and the reverse: `(type, id)` → the file that is
  really there, via the graph node first and the pattern only as a fallback.
- **relocation** — what actually moves when an entity moves, which is decided by the
  type's declared shape and never by comparing the two paths.

Minting lives here too, because "the next id" is a question about what the pattern's
numeric slot already holds.

The pattern arithmetic itself is not here: a type's
:class:`~a2kay.core.vault_placement.VaultPlacement` answers what the pattern demands and
what a path fills, knowing nothing of a vault root or a graph. This adds the two things
that need both — a real directory to resolve against, and the index to ask where an
entity actually is.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core.file_pattern import PatternError
from a2kay.core.slug import DEFAULT_MAX_LENGTH, word_slugify
from a2kay.core.typed_errors import InternalError, InvalidArgumentError, NotFoundError
from a2kay.core.uri import EntityURI
from a2kay.core.vault_placement import PARENT_PATH
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.ontology_store import OntologyStore

# A UTC date id/slug (journal-kind D-B): matched to derive {yyyy}/{mm} pattern args
# from an id like "2026-07-14" without any core file_pattern change.
# A YYYY-MM-DD *prefix*, not a whole id (call-kind): `journal` is identified by the
# date alone, `call` by the recording's UTC start instant (`2026-08-20_16-30-33Z`).
# Both thread into the same dated folder. The trailing guard keeps `2026-08-201`
# from reading as a date with a stray digit.
_DATE_ID_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?![0-9-])")


#: What deleted entities' ids were, per type, in the vault so it travels with it: the highest
#: number for a numeric kind, every slug for a slug-named one. An id once given out is never
#: given out again (ids-never-reused): a link to it written outside the vault — a memory
#: file, the build repo — would reach unrelated content (a2kay-p0h0.86).
RETIRED_IDS = ".a2kay/retired-ids.json"


class EntityPlacement:
    """Path resolution for one vault, against the live ontology and graph."""

    def __init__(self, vault: Path, ontology: OntologyStore, graph: GraphReads) -> None:
        self._vault = vault
        self._ontology = ontology
        self._graph = graph

    # --- resolution -------------------------------------------------------

    def path_for(self, schema: EntityType, args: dict[str, Any]) -> Path:
        """The file an entity with ``args`` is written to.

        A value the pattern cannot take — a word where ``{id:03}`` needs a number — is
        the caller's input error, named, never a crash from the pattern engine.
        """
        try:
            return self._vault / schema.placement.path_for(args)
        except PatternError as exc:
            msg = f"placement_arg_invalid: {schema.name} is placed at {schema.placement.pattern}; {exc}"
            raise InvalidArgumentError(msg, details={"argument": "args", "value": {k: str(v) for k, v in args.items()}}) from exc

    def existing_path(self, type_: str, id_: str) -> Path:
        """The on-disk file for ``(type, id)`` — graph node first, pattern as fallback.

        Delegates to the shared resolver so ``entity.read`` and the
        ``kay://entity/{type}/{id}`` MCP resource cannot diverge onto different files
        (a2kay-mcp-resources).
        """
        return resolve_entity_path(self._vault, self._ontology.schemas, self._graph, type_, id_)

    def rel(self, path: Path) -> str:
        """``path`` as the vault-relative string every index and wire model uses."""
        return str(path.relative_to(self._vault))

    def parent_path_of(self, parent: EntityURI | None) -> str:
        """The folder a child of ``parent`` is placed in: the parent's own folder."""
        if parent is None:
            msg = "this type requires a parent (file_pattern uses {parent_path})"
            raise InvalidArgumentError(msg, details={"argument": "parent"})
        node = self._graph.get_node(str(parent))
        if node is None or node.path is None:
            msg = f"parent not found: {parent}"
            raise NotFoundError(msg, details={"ref": f"{parent.type}/{parent.id}"})
        return str((self._vault / node.path).parent.relative_to(self._vault))

    # --- args -------------------------------------------------------------

    def build_args(self, schema: EntityType, *, id_: str, title: str | None, parent: EntityURI | None) -> dict[str, Any]:
        """The placeholders an entity's file name needs (entity-is-fields-and-meta D7).

        ``{slug}`` renders from the entity, never from a caller's argument: for a kind
        whose name also has an ``{id}`` or ``{n}`` slot it is the slug of the title (the
        id when there is none); for a slug-named kind it is the id, since there the id
        IS the name.
        """
        needed = set(schema.placement.for_parent(has_parent=parent is not None).placeholders)
        parent_path = self.parent_path_of(parent) if PARENT_PATH in needed else None
        args = self.fill_args(schema, id_=id_, title=title, parent_path=parent_path)
        if "n" in needed:
            args["n"] = self.next_position(schema, args)
        return args

    @staticmethod
    def fill_args(
        schema: EntityType, *, id_: str, title: str | None, parent_path: str | None, n: int | str | None = None
    ) -> dict[str, Any]:
        """:meth:`build_args` without the vault: the same placeholders from facts already in hand.

        ``parent_path`` is the folder the parent is placed in (``None``: no parent); ``n`` is
        a position to keep, as a rename does. A create leaves ``n`` out and mints it.
        """
        needed = set(schema.placement.for_parent(has_parent=parent_path is not None).placeholders)
        args: dict[str, Any] = {"id": id_}
        if {"id", "n"} & needed:
            args["slug"] = word_slugify(title) if title else id_
        else:
            args["slug"] = id_
        if parent_path is not None:
            args[PARENT_PATH] = parent_path
        # Date-derived placeholders (journal-kind D-B): {yyyy}/{mm} thread from a
        # YYYY-MM-DD id — no core file_pattern change, just args the pattern needs.
        if {"yyyy", "mm"} & needed:
            match = _DATE_ID_RE.match(id_)
            if match:
                args.setdefault("yyyy", match.group(1))
                args.setdefault("mm", match.group(2))
        if "n" in needed and n is not None:
            args["n"] = n
        return args

    def id_on_disk(self, schema: EntityType, args: dict[str, Any]) -> bool:
        """Whether a file already holds this id under ANY name — what the graph cannot see.

        The name renders from the title (D7), so an unindexed file with the same id and
        a different title is at a different path; a path check alone would let a create
        write a second file for one id. Only a pattern whose name carries ``{id}`` can be
        asked; an ``{n}`` or slug-named kind is covered by the path and the graph.
        """
        placement = schema.placement.for_parent(has_parent=PARENT_PATH in args)
        if "id" not in placement.placeholders or "slug" not in placement.placeholders:
            return False
        try:
            rel = placement.path_for({**args, "slug": "__ANY__"})
        except PatternError:
            return False
        return any(self._vault.glob(rel.replace("__ANY__", "*")))

    # --- positions (ADR 0036) --------------------------------------------

    def next_position(self, schema: EntityType, args: dict[str, Any]) -> int:
        """The ``{n}`` a new file takes in its folder: the highest already there, plus one.

        A position counts siblings in ONE folder, so decisions number from 1 in every
        project; it is never the entity's id, which is minted vault-wide. The highest
        rather than the count, so a deleted number is never reused and a link written
        as "decision 3 of this project" never silently changes what it names.

        ``args`` must already hold the placeholders ahead of ``{n}`` (``parent_path``):
        they name the folder. A folder that does not exist yet has no siblings.
        """
        segments = schema.placement.for_parent(has_parent=PARENT_PATH in args).pattern.split("/")
        at = next(i for i, segment in enumerate(segments) if "n" in fp.placeholders(segment))
        folder = self._vault / fp.resolve("/".join(segments[:at]), args) if at else self._vault
        highest = 0
        if folder.is_dir():
            for entry in folder.iterdir():
                captured = (fp.reverse_match(segments[at], entry.name) or {}).get("n")
                if captured is not None:
                    highest = max(highest, int(captured))
        return highest + 1

    # --- minting ----------------------------------------------------------

    def mint_id(self, type_: str) -> str:
        """The next vault-global id for a numeric type (folds the old ``next_id``).

        ``max(existing numeric id for this type) + 1``, in **canonical** (unpadded) form
        — ADR 0032. The zero-padding a ``{n:04}`` pattern wants is applied by
        :func:`a2kay.core.file_pattern.resolve`, which formats the placeholder to its
        declared width, so minting a padded value here only ever produced an id that
        disagreed with the one the indexer derived. Ids are vault-global, never
        per-parent (§7 item 8).

        Asks the GRAPH, which already holds every indexed entity's id, rather than
        re-walking every ``.md`` in the vault per create. The trade is real and bounded:
        the graph cannot see a matching file that exists and has never been indexed. Two
        things cover it — minting runs inside the store's write scope, so no concurrent
        create can interleave, and ``create`` still refuses when the resolved path
        already exists, so an unindexed file collides loudly instead of being clobbered.
        """
        top = self._retired().get(type_, 0)
        return str(max(self._graph.max_numeric_id(type_), top if isinstance(top, int) else 0) + 1)

    def retired(self, type_: str, id_: str) -> bool:
        """Whether ``id_`` is a slug a deleted entity of ``type_`` held. A number is only kept
        as the highest one, so a lower number may never have been used: :meth:`mint_id` skips
        past them all, an explicit one is not refused."""
        held = self._retired().get(type_)
        return isinstance(held, list) and id_ in held

    def free_slug(self, type_: str, slug: str) -> str:
        """``slug``, or ``slug-2``, ``slug-3``… past every one a deleted entity held."""
        n, out = 1, slug
        while self.retired(type_, out):
            n += 1
            out = f"{slug}-{n}"
        return out

    def mint_slug(self, type_: str, title: str, parent: EntityURI | None) -> str:
        """The id a slug-named ``type_`` takes from ``title``: its slug (cut at a word boundary), made unique.

        A slug a deleted entity held goes to ``slug-2``, ``slug-3``… (:meth:`free_slug`). One a live entity of the
        type holds tries ``<parent>-<slug>`` first, when the entity is created under a parent: ``tenex-payments-risks``
        says what ``risks-2`` does not. Then ``slug-2``, ``slug-3``… past every taken one.
        """
        slug = word_slugify(title)

        def taken(candidate: str) -> bool:
            return self.retired(type_, candidate) or self._graph.get_node(str(EntityURI(type=type_, id=candidate))) is not None

        out = self.free_slug(type_, slug)
        if not taken(out):
            return out
        if parent is not None and not taken(prefixed := word_slugify(f"{parent.id}-{slug}", max_length=DEFAULT_MAX_LENGTH)):
            return prefixed
        n = 2
        while taken(out := f"{slug}-{n}"):
            n += 1
        return out

    def retire(self, type_: str, id_: str, *, numeric: bool) -> str | None:
        """Record a deleted id so it is never given out again: the highest number for a
        ``numeric`` kind, the slug itself for a slug-named one.

        Returns the file it wrote (vault-relative), ``None`` when nothing changed.
        """
        retired = self._retired()
        if not retire_id(retired, type_, id_, numeric=numeric):
            return None
        write_retired(self._vault, retired)
        return RETIRED_IDS

    def _retired(self) -> dict[str, int | list[str]]:
        return read_retired(self._vault)

    # --- relocation -------------------------------------------------------

    @staticmethod
    def relocate(schema: EntityType, old_path: Path, new_path: Path) -> None:
        """Move ``old_path`` to ``new_path``, carrying the owning directory for a
        container so nested children travel with it. Cross-device renames fall back to
        copy+delete.

        What moves is decided by the type's shape, never by the two paths. The filename
        test this replaced — ``old_path.name == new_path.name and old_dir != new_dir`` —
        is always true under ``move``, which is id-preserving, so a ``{parent_path}``-rooted
        LEAF looked folder-rooted and the directory it merely shares with its siblings was
        moved instead of the file. ``placement.is_container`` reads the declared ``shape``
        or infers it from ``file_pattern``, and ``{parent_path}`` never makes a container:
        it is the parent's path, not this node's identity.
        """
        src, dst = (old_path.parent, new_path.parent) if schema.placement.is_container else (old_path, new_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            src.replace(dst)
        except OSError:  # cross-device — copy then remove, leaving an audit trail
            import shutil  # noqa: PLC0415 — only needed on the rare cross-device path

            if src.is_dir():
                shutil.copytree(src, dst)
                shutil.rmtree(src)
            else:
                shutil.copy2(src, dst)
                src.unlink()


# --- the retired-ids ledger, as plain data ---------------------------------


def read_retired(vault: Path) -> dict[str, int | list[str]]:
    """The vault's retired ids: per type the highest number or the list of slugs; empty when none."""
    try:
        raw: dict[str, int | list[str]] = json.loads((vault / RETIRED_IDS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return raw


def retire_id(retired: dict[str, int | list[str]], type_: str, id_: str, *, numeric: bool) -> bool:
    """Record ``id_`` in ``retired`` (edited in place); ``True`` when that changed anything.

    The one rule for both shapes, so a delete and a rename retire an id the same way.
    """
    held = retired.get(type_)
    if numeric:
        if not id_.isdigit() or (isinstance(held, int) and int(id_) <= held):
            return False
        retired[type_] = int(id_)
        return True
    slugs = held if isinstance(held, list) else []
    if id_ in slugs:
        return False
    retired[type_] = sorted([*slugs, id_])
    return True


def write_retired(vault: Path, retired: dict[str, int | list[str]]) -> None:
    """Write the ledger back, types in order."""
    path = vault / RETIRED_IDS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(sorted(retired.items())), indent=2) + "\n", encoding="utf-8")


# --- where a declared entity lives, when the index cannot be asked ---------


def declared_path(schemas: dict[str, EntityType], type_: str, *, id_: str) -> str | None:
    """The vault-relative path an entity of ``type_`` with ``id_`` would occupy.

    ``None`` when the type is not registered, or when its path cannot be derived from an
    id alone (a ``{n}`` position, or an id the pattern cannot take).

    Asking the ontology is the whole point. The type's ``file_pattern`` is the single
    declaration of where its entities live, and code that spells the path instead is a
    second declaration that cannot be edited by the person who owns the first.
    """
    schema = schemas.get(type_)
    if schema is None or "n" in schema.placement.placeholders:
        # A `{n}` is a position among siblings (ADR 0036): it cannot be derived from an id.
        return None
    try:
        return schema.placement.path_for({"id": id_, "slug": id_})
    except PatternError:
        return None  # an id this kind's pattern cannot place names no file


def profile_kernel_path(schemas: dict[str, EntityType]) -> str:
    """Where the identity kernel lives, as the ``profile`` kind places it.

    ``profile`` is a core kind (ADR 0037), registered on every vault, so there is no
    fallback: a vault may move its kernel, never lose the kind. An unloaded ontology is
    the one way to reach the raise, and it is a bug.
    """
    placed = declared_path(schemas, "profile", id_="me")
    if placed is None:
        require_type(schemas, "profile")
        msg = "profile_kernel_unplaceable: the profile kind's file_pattern cannot place id 'me'"
        raise InternalError(msg)
    return placed


# --- one file for (type, id): shared by the store's reads and the MCP resource ---
#
# `EntityStore.get` parses the file this names and the ``kay://entity/{type}/{id}``
# resource returns it verbatim; one resolver keeps the two from drifting onto different
# files (a2kay-mcp-resources).


def resolve_entity_path(vault: Path, schemas: dict[str, EntityType], graph: GraphReads, type_: str, id_: str) -> Path:
    """Resolve ``(type, id)`` to its file via the graph node, else by file pattern.

    Raises ``UnknownTypeError`` for an unregistered type (with the registered
    set) and ``NotFoundError`` for a registered type whose file is missing.
    """
    schema = require_type(schemas, type_)
    node = graph.get_node(str(EntityURI(type=type_, id=id_)))  # canonical by construction
    if node is not None and node.path is not None:
        path = vault / node.path
        if path.exists():
            return path
    if not schema.placement.needs_parent:
        candidate = _guessed_path(vault, schema, id_)
        if candidate is not None and candidate.exists():
            return candidate
    msg = f"not_found: {type_}/{id_}"
    raise NotFoundError(msg, details={"ref": f"{type_}/{id_}"})


def _guessed_path(vault: Path, schema: EntityType, id_: str) -> Path | None:
    """Where an unindexed entity would be if its pattern needs nothing but the id.

    ``None`` when it cannot be guessed: a ``{n}`` is a position, not an id (ADR 0036),
    and an id the pattern cannot take (a word under ``{id:03}``) names no file.
    """
    if "n" in schema.placement.placeholders:
        return None
    try:
        return vault / schema.placement.path_for({"id": id_, "slug": id_})
    except PatternError:
        return None


def read_entity_markdown(vault: Path, schemas: dict[str, EntityType], graph: GraphReads, type_: str, id_: str) -> str:
    """Return the entity's canonical on-disk markdown (verbatim file content)."""
    return resolve_entity_path(vault, schemas, graph, type_, id_).read_text(encoding="utf-8")


__all__ = [
    "EntityPlacement",
    "declared_path",
    "profile_kernel_path",
    "read_entity_markdown",
    "read_retired",
    "resolve_entity_path",
    "retire_id",
    "write_retired",
]
