"""``VaultPlacement`` — where a type's entities live, as a thing rather than a string.

:class:`~a2kay.core.schema.EntityType` mixes two questions that read alike and change
for different reasons: what a type IS (fields, relations, body policy, composition) and
where its entities GO. The second one had no name, so it travelled as a bare
``file_pattern`` string plus whoever happened to import ``core.file_pattern`` — fifteen
call sites in eight modules, each pairing the string with the module by hand::

    fp.resolve(schema.file_pattern, args)
    fp.reverse_match(schema.file_pattern, rel)
    {"id", "n"} & set(fp.placeholders(schema.file_pattern))
    "{parent_path}" in schema.file_pattern

Every one of those is a question about placement asked in terms of the pattern's
spelling. Here they are the questions: :meth:`path_for`, :meth:`match`,
:attr:`mints_numeric_id`, :attr:`needs_parent`. A caller holding a placement no longer
imports the resolver, and ``"{parent_path}" in pattern`` — a substring test standing in
for "does this type nest under a parent" — stops being written twice.

**The ontology file format does not change.** ``file_pattern`` and ``shape`` stay
authored keys on ``EntityType``, which IS the ``.yml`` (AGENTS.md §2: a model is a
codec). A nested ``placement:`` block would be a migration of every plugin and every
user's vault to buy nothing a property does not already buy. :attr:`EntityType.placement`
derives this from those keys.

``Shape`` and :func:`infer_shape` live here rather than in ``core.schema`` because shape
IS a placement fact: a type is a container when it owns its own folder, which is a
statement about the pattern and nothing else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from a2kay.core import file_pattern as fp

# A type's file shape (D7 / shape-and-convert): a ``leaf`` is a flat file whose
# basename carries the node id/slug; a ``container`` is a per-node folder holding
# a ``README.md`` plus any children.
Shape = Literal["leaf", "container"]

# This node's OWN identity placeholders: ``{id}`` or ``{slug}``. ``{parent_path}``
# is the *parent's* path (never this node's identity) and ``{n}`` is an ordinal
# counter, so neither marks a node's own folder.
_OWN_ID_RE = re.compile(r"\{(?:id|slug)(?:[:!][^}]*)?\}")

#: The placeholder naming a parent's path. A pattern carrying it places the entity
#: UNDER another entity, which is what makes a parent mandatory on create.
PARENT_PATH = "parent_path"

#: Placeholders that a2kay fills with a minted number when the caller supplies none.
_MINTED = frozenset({"id", "n"})


def infer_shape(file_pattern: str) -> Shape:
    """Infer a type's shape from its ``file_pattern`` (D-1).

    A node is a ``container`` iff it **owns its own folder** — i.e. one of its own
    identity placeholders (``{id}`` or ``{slug}``) appears in a *directory* segment
    of the pattern (``Projects/{id}-{slug}/README.md``, ``People/{id}-{slug}/README.md``).
    Otherwise it is a ``leaf`` — a flat file, whether its id/slug lives in the
    basename (``Notes/{slug}.md``, ``…/decisions/{n:04}-{slug}.md``) or it is a
    parent-nested singleton with no own placeholder at all (``{parent_path}/timeline.md``,
    ``Profile/me.md``). ``{parent_path}`` never makes a container: it is the
    parent's path, not this node's identity.
    """
    directory_segments = file_pattern.split("/")[:-1]
    owns_folder = any(_OWN_ID_RE.search(seg) for seg in directory_segments)
    return "container" if owns_folder else "leaf"


@dataclass(frozen=True)
class VaultPlacement:
    """Where one type's entities live in the vault.

    Built from an :class:`~a2kay.core.schema.EntityType` (``schema.placement``), never
    authored directly. Holds no vault root and touches no filesystem: every path it
    returns is vault-relative, and deciding what is on disk stays with the caller that
    holds the root.
    """

    #: The authored ``file_pattern``, kept because the ontology wire echoes it verbatim.
    pattern: str
    #: The resolved shape — the type's declared ``shape`` if it set one, else inferred.
    shape: Shape
    #: Where an entity created with no parent goes, for a kind that may sit either at
    #: the root or under a parent (ontology-v2 D9). ``None``: one place only.
    root: str | None = None

    def _pattern_for(self, args: dict[str, Any]) -> str:
        """The nested pattern when ``args`` names a parent, else the root one if declared."""
        if self.root is not None and PARENT_PATH not in args:
            return self.root
        return self.pattern

    def patterns(self) -> tuple[str, ...]:
        """Every pattern an entity of this type may be stored under, nested first."""
        return (self.pattern,) if self.root is None else (self.pattern, self.root)

    def for_parent(self, *, has_parent: bool) -> VaultPlacement:
        """The single-pattern placement a create uses, given whether it names a parent."""
        if self.root is None or has_parent:
            return VaultPlacement(pattern=self.pattern, shape=self.shape)
        return VaultPlacement(pattern=self.root, shape=self.shape)

    # --- paths ------------------------------------------------------------

    def path_for(self, args: dict[str, Any]) -> str:
        """The vault-relative path for an entity, given the pattern's placeholders.

        Raises ``PatternError`` when ``args`` misses one the pattern needs.
        """
        return fp.resolve(self._pattern_for(args), args)

    def match(self, rel_path: str) -> dict[str, str] | None:
        """The placeholders ``rel_path`` fills, or ``None`` when it is not this type's.

        The inverse of :meth:`path_for`, and the question every walker asks: the
        indexer, the reconciler, the sync gate and a move all need to know whether a
        path belongs to a type and what its id/slug/parent were.
        """
        for pattern in self.patterns():
            captures = fp.reverse_match(pattern, rel_path)
            if captures is not None:
                return captures
        return None

    def specificity_of(self, rel_path: str) -> int:
        """The specificity of whichever pattern ``rel_path`` matched (0 when none did)."""
        for pattern in self.patterns():
            if fp.reverse_match(pattern, rel_path) is not None:
                return fp.pattern_specificity(pattern)
        return 0

    def directory_hint(self) -> str:
        """The fixed head of the pattern, for telling a human where a type lives.

        ``Projects/{id}-{slug}/README.md`` → ``Projects/``; a pattern that starts with a
        placeholder (``{parent_path}/timeline.md``) has no fixed head and is returned
        whole, because "under its parent" is the honest answer and the pattern says it.
        A pattern with no placeholder (``Profile/me.md``) is one file, returned as is.
        """
        pattern = self.root or self.pattern
        if "{" not in pattern:
            return pattern
        head = pattern.split("{", 1)[0].rstrip("/")
        return f"{head}/" if head else pattern

    # --- what the pattern demands -----------------------------------------

    @property
    def placeholders(self) -> tuple[str, ...]:
        """Placeholder names in the order they appear, duplicates kept."""
        return tuple(fp.placeholders(self.pattern))

    @property
    def needs_parent(self) -> bool:
        """Whether an entity of this type must be created under a parent.

        True when the pattern carries ``{parent_path}`` and the kind declares no root
        pattern to fall back on. Written as a substring test in two modules before this
        existed, which is two places to get the brace spelling subtly wrong.
        """
        return PARENT_PATH in self.placeholders and self.root is None

    @property
    def can_nest(self) -> bool:
        """Whether an entity of this type may sit under a parent (it may also sit at the root)."""
        return PARENT_PATH in self.placeholders

    @property
    def mints_numeric_id(self) -> bool:
        """Whether a create with no id gets a minted number.

        True when the pattern has an ``{id}`` or ``{n}`` slot to put one in. A type
        keyed by slug alone has nowhere to write a number, so nothing is minted.
        """
        return bool(_MINTED & set(self.placeholders))

    @property
    def is_container(self) -> bool:
        """Whether an entity of this type owns its own folder (so a move moves the folder)."""
        return self.shape == "container"

    @property
    def specificity(self) -> int:
        """Literal (non-placeholder) character count — how tightly the pattern constrains.

        The tie-break when several types' patterns match one path: more fixed structure
        is a stronger type signal.
        """
        return fp.pattern_specificity(self.pattern)


__all__ = ["PARENT_PATH", "Shape", "VaultPlacement", "infer_shape"]
