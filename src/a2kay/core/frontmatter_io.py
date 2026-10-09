"""Read and write `.md` files with YAML frontmatter — the shelf's ``any-frontmatter``.

Comments and key order kept, every malformation one :class:`FrontmatterError`, writes
atomic. a2kay adds nothing here; the module keeps the import path its callers use.
"""

from __future__ import annotations

from any_frontmatter import FENCE, Document, FrontmatterError, dump, parse, read, write

__all__ = ["FENCE", "Document", "FrontmatterError", "dump", "parse", "read", "write"]
