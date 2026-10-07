## Why

mcp-feedback r4 §6b B: a raw machine transcript is one line of ~62K chars under a heading. A line was
the smallest part a read could return, so the line became one part (`lines:3-3`) larger than a read's
budget; reading it gave the first ~800 chars and an outline offering `lines:3-3` again. The rest of the
line could be reached only by `section="*"`, ~112 KB, which overflows the client. A `find` passage on
such a line named the heading, which led into the same loop. Bead a2kay-p0h0.73.

## What Changes

- A line longer than one part is cut at word breaks into parts of its own characters,
  `lines:N:A-B` (characters `A` to `B` of line `N`, 0-based, `B` excluded), each within a part's
  budget. `read(ref, section="lines:N:A-B")` opens one.
- A search chunk inside such a line names its own characters as its section, so a passage opens the
  window around the hit. The search index rebuilds once (schema 7).

## Impact

- Specs: entity-crud "A long body reads as its lead and an outline" (new requirement beside it),
  vault-search (new requirement).
- Code: `core/sections.py`, `services/search/chunk.py`, `services/search/index.py`.
