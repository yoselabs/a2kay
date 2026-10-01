"""The kind a file adopted from the drop folder becomes (ADR 0037).

The drop-folder sweep (``adopt-inbox``) turns each settled file into a ``dropped_file``
entity with ``status: unlinked`` and never links it to a real one itself: it asks the
owner what the file is, and links it from the answer (asks).
"""

from __future__ import annotations

#: The quarantine kind a dropped file becomes (ADR 0037; formerly ``inbox_file``).
DROPPED_KIND = "dropped_file"
UNLINKED = "unlinked"
LINKED = "linked"

__all__ = ["DROPPED_KIND", "LINKED", "UNLINKED"]
