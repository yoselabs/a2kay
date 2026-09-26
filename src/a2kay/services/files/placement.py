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

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core.file_pattern import PatternError
from a2kay.core.inbox import INBOX_DIR
from a2kay.core.typed_errors import NotFoundError, ValidationError
from a2kay.core.uri import EntityURI
from a2kay.core.vault_placement import PARENT_PATH
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore

# A UTC date id/slug (journal-kind D-B): matched to derive {yyyy}/{mm} pattern args
# from an id like "2026-07-14" without any core file_pattern change.
# A YYYY-MM-DD *prefix*, not a whole id (call-kind): `journal` is identified by the
# date alone, `call` by the recording's UTC start instant (`2026-08-20_16-30-33Z`).
# Both thread into the same dated folder. The trailing guard keeps `2026-08-201`
# from reading as a date with a stray digit.
_DATE_ID_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?![0-9-])")


class EntityPlacement:
    """Path resolution for one vault, against the live ontology and graph."""

    def __init__(self, vault: Path, ontology: OntologyStore, graph: GraphStore) -> None:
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
            raise ValidationError(msg, details={"reason": "placement_arg_invalid", "type": schema.name}) from exc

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

    def resolve_parent_path(self, parent: str | None) -> str:
        if not parent:
            msg = "this type requires a parent (file_pattern uses {parent_path})"
            raise ValidationError(msg)
        uri, _candidates = self._graph.resolve(parent, source_type="unknown")
        if uri is None:
            msg = f"parent not found or ambiguous: {parent}"
            raise NotFoundError(msg)
        node = self._graph.get_node(uri)
        if node is None or node.path is None:
            msg = f"parent has no indexed path: {parent}"
            raise NotFoundError(msg)
        return str((self._vault / node.path).parent.relative_to(self._vault))

    # --- args -------------------------------------------------------------

    def build_args(
        self,
        schema: EntityType,
        *,
        id_: str | None = None,
        slug: str | None = None,
        parent: str | None = None,
        extra: dict[str, Any],
    ) -> dict[str, Any]:
        needed = set(schema.placement.placeholders)
        if extra:
            # `args` fills file_pattern placeholders only (id/slug/parent_path/etc, or
            # the `parent` fallback below) — entity *content* fields (title, status, ...)
            # belong in `frontmatter`. A caller that puts content fields here would
            # otherwise have them silently dropped (fp.resolve ignores unused keys),
            # writing a corrupted document with no error at all.
            unexpected = set(extra) - needed - {"parent"}
            if unexpected:
                msg = (
                    f"args_unexpected_keys: {sorted(unexpected)} — args fills file_pattern "
                    "placeholders (id/slug/parent_path/...), not entity content; put content "
                    "fields in frontmatter instead"
                )
                raise ValidationError(
                    msg,
                    details={"reason": "args_unexpected_keys", "keys": sorted(unexpected)},
                )
        args: dict[str, Any] = {}
        if id_ is not None:
            args["id"] = id_
        if slug is not None:
            args["slug"] = slug
        elif id_ is not None and "slug" in needed and not ({"id", "n"} & needed):
            # A type identified purely by {slug} (no {id}/{n} placeholder) accepts an
            # id_ as its own slug too — e.g. journal, whose id AND slug are both the
            # UTC date (journal-kind D-B). No caller has to pass the same value twice.
            args["slug"] = id_
        if extra:
            args.update(extra)
        if PARENT_PATH in needed:
            args["parent_path"] = self.resolve_parent_path(parent or (extra or {}).get("parent"))
        # Date-derived placeholders (journal-kind D-B): {yyyy}/{mm} thread from a
        # YYYY-MM-DD id/slug — no core file_pattern change, just args the pattern
        # needs. A no-op for any pattern that does not declare {yyyy}/{mm}.
        if {"yyyy", "mm"} & needed:
            date_source = args.get("slug") or args.get("id")
            match = _DATE_ID_RE.match(str(date_source)) if date_source else None
            if match:
                args.setdefault("yyyy", match.group(1))
                args.setdefault("mm", match.group(2))
        if "n" in needed and "n" not in args:
            args["n"] = self.next_position(schema, args)
        return args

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
        segments = schema.placement.pattern.split("/")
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
        return str(self._graph.max_numeric_id(type_) + 1)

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


# --- where a declared entity lives, when the index cannot be asked ---------


#: The profile kernel's location when no ``profile`` type is registered.
#:
#: The kernel is ADR-0016 identity config that a vault has whether or not its pack
#: declares a ``profile`` kind — the ``kernel`` pack does not. This is the ONE place that
#: spelling exists; seven call sites used to carry their own copy, while the ``k`` pack's
#: own ``profile.yml`` already declared ``file_pattern: Profile/me.md`` and was ignored.
PROFILE_KERNEL_FALLBACK = "Profile/me.md"


def declared_path(schemas: dict[str, EntityType], type_: str, *, id_: str) -> str | None:
    """The vault-relative path an entity of ``type_`` with ``id_`` would occupy.

    ``None`` when the type is not registered — which is a real state, not an error: a
    vault built from the ``kernel`` pack has an identity kernel and no ``profile`` kind.
    Callers pair this with the fallback constant above.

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
    """Where the identity kernel lives — declared if the ``profile`` kind is registered."""
    return declared_path(schemas, "profile", id_="me") or PROFILE_KERNEL_FALLBACK


def inbox_dir_path(schemas: dict[str, EntityType]) -> str:
    """The directory adopted inbox files land in, from ``inbox_file``'s own pattern."""
    declared = declared_path(schemas, "inbox_file", id_="x")
    return str(PurePosixPath(declared).parent) if declared else INBOX_DIR


# --- one file for (type, id): shared by the store's reads and the MCP resource ---
#
# `EntityStore.get` parses the file this names and the ``kay://entity/{type}/{id}``
# resource returns it verbatim; one resolver keeps the two from drifting onto different
# files (a2kay-mcp-resources).


def resolve_entity_path(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, type_: str, id_: str) -> Path:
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
    raise NotFoundError(msg)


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


def read_entity_markdown(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, type_: str, id_: str) -> str:
    """Return the entity's canonical on-disk markdown (verbatim file content)."""
    return resolve_entity_path(vault, schemas, graph, type_, id_).read_text(encoding="utf-8")


__all__ = [
    "PROFILE_KERNEL_FALLBACK",
    "EntityPlacement",
    "declared_path",
    "inbox_dir_path",
    "profile_kernel_path",
    "read_entity_markdown",
    "resolve_entity_path",
]
