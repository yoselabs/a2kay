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

from a2kay.services.files.reid.apply import apply_reid
from a2kay.services.files.reid.model import Move, ReidPlan
from a2kay.services.files.reid.plan import plan_reid

__all__ = ["Move", "ReidPlan", "apply_reid", "plan_reid"]
