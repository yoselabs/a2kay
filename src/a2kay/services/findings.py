"""A finding: one rule an entity breaks, named by its check, with a reason that teaches the fix.

Its own module so the rule modules (``validation``, ``content_checks``) build the same value
without importing each other. ``validation`` re-exports it, where callers have always found it.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import CheckName


@dataclass(frozen=True)
class Finding:
    """A single validation finding (``check`` + ``reason``). Severity is not carried
    here — it is the bucket a finding lands in on a :class:`ValidationResult`
    (``warnings`` vs ``errors``) that grades it (glossary: Finding).

    ``field`` names the top-level field the finding is about, when it is about one;
    ``facts`` carries what a refusal puts in its ``details`` beyond that (a
    ``link_target`` finding's ``ref``, ``actual_kind`` and ``accepted_kinds``). Neither
    takes part in equality: two findings are the same finding by check and reason."""

    check: CheckName
    reason: str
    field: str | None = dataclasses.field(default=None, compare=False)
    facts: Mapping[str, Any] | None = dataclasses.field(default=None, compare=False)


__all__ = ["Finding"]
