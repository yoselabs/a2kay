"""Total reads of untyped frontmatter values — the shelf's ``any_frontmatter.coerce``.

A malformed value is a miss for that one field, never an exception that takes a
whole-vault walk down (`567297a`: one job file with ``timeout_seconds: "5m"`` hid every
job in the directory). "Wrote nothing" is the same four empties as ``lean_wire.is_empty``
(AGENTS.md §2, one notion of absence); ``tests/core/schema/test_coerce.py`` holds them equal.

Deliberately *not* ``JobMeta._as_text_sequence``: there a bare scalar is a one-item
sequence and empty strings survive, because a job's ``triggers: "note.created"`` is one
trigger.
"""

from __future__ import annotations

from any_frontmatter import opt_str, str_seq

__all__ = ["opt_str", "str_seq"]
