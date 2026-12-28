from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from a2kay.core.files import file_pattern as fp

Shape = Literal["leaf", "container"]

_OWN_ID_RE = re.compile(r"\{(?:id|slug)(?:[:!][^}]*)?\}")

PARENT_PATH = "parent_path"


def infer_shape(file_pattern: str) -> Shape:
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

    pattern: str
    shape: Shape
    root: str | None = None

    def _pattern_for(self, args: dict[str, object]) -> str:
        if self.root is not None and PARENT_PATH not in args:
            return self.root
        return self.pattern

    def patterns(self) -> tuple[str, ...]:
        return (self.pattern,) if self.root is None else (self.pattern, self.root)

    def for_parent(self, *, has_parent: bool) -> VaultPlacement:
        if self.root is None or has_parent:
            return VaultPlacement(pattern=self.pattern, shape=self.shape)
        return VaultPlacement(pattern=self.root, shape=self.shape)

    def path_for(self, args: dict[str, object]) -> str:
        return fp.resolve(self._pattern_for(args), args)

    def match(self, rel_path: str) -> dict[str, str] | None:
        for pattern in self.patterns():
            captures = fp.reverse_match(pattern, rel_path)
            if captures is not None:
                return captures
        return None

    def specificity_of(self, rel_path: str) -> int:
        for pattern in self.patterns():
            if fp.reverse_match(pattern, rel_path) is not None:
                return fp.pattern_specificity(pattern)
        return 0

    def directory_hint(self) -> str:
        pattern = self.root or self.pattern
        if "{" not in pattern:
            return pattern
        head = pattern.split("{", 1)[0].rstrip("/")
        return f"{head}/" if head else pattern

    @property
    def placeholders(self) -> tuple[str, ...]:
        return tuple(fp.placeholders(self.pattern))

    @property
    def needs_parent(self) -> bool:
        return PARENT_PATH in self.placeholders and self.root is None

    @property
    def can_nest(self) -> bool:
        return PARENT_PATH in self.placeholders

    @property
    def is_container(self) -> bool:
        return self.shape == "container"

    @property
    def specificity(self) -> int:
        return fp.pattern_specificity(self.pattern)


__all__ = ["PARENT_PATH", "Shape", "VaultPlacement", "infer_shape"]
