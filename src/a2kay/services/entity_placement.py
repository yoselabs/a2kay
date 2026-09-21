"""Where an entity's bytes go — every `file_pattern` question, answered in one place.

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
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core.typed_errors import NotFoundError, ValidationError
from a2kay.services.entity_reader import resolve_entity_path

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
        return self._vault / fp.resolve(schema.file_pattern, args)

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
        needed = set(fp.placeholders(schema.file_pattern))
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
            args.setdefault("n", id_)
        if slug is not None:
            args["slug"] = slug
        elif id_ is not None and "slug" in needed and not ({"id", "n"} & needed):
            # A type identified purely by {slug} (no {id}/{n} placeholder) accepts an
            # id_ as its own slug too — e.g. journal, whose id AND slug are both the
            # UTC date (journal-kind D-B). No caller has to pass the same value twice.
            args["slug"] = id_
        if extra:
            args.update(extra)
        if "parent_path" in needed:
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
        return args

    # --- minting ----------------------------------------------------------

    @staticmethod
    def mints_numeric_id(schema: EntityType) -> bool:
        """True when the type's file_pattern carries an ``{id}`` or ``{n}`` slot.

        Only such types auto-mint (lean-mcp-surface D-2); the minted value is a
        vault-global numeric ordinal. A slug-only type (e.g. ``Notes/{slug}.md``) has no
        ``{id}``/``{n}`` placeholder and keeps requiring a slug. Width is independent:
        ``{id}`` mints ``str(n)``, ``{id:04}`` mints a zero-padded id.
        """
        return bool({"id", "n"} & set(fp.placeholders(schema.file_pattern)))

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
        moved instead of the file. ``effective_shape`` reads the declared ``shape`` or
        infers it from ``file_pattern``, and ``{parent_path}`` never makes a container: it
        is the parent's path, not this node's identity.
        """
        src, dst = (old_path.parent, new_path.parent) if schema.effective_shape() == "container" else (old_path, new_path)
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


__all__ = ["EntityPlacement"]
