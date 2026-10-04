## Why

The agent review read one project and got 89.7K back
(`docs/research/mcp-feedback/05-read-granularity.md`): 21K of body and 64K of
`contained_in` backlinks, one per child, with no cap. The same review found three orientation
gaps in `intro` (`06-orientation.md`, `04-loud-closed-world.md`):

- `user` read `Profile/me.md`, which the live vault does not have, and returned null with no
  hint; the regen jobs that should have made it had failed for months.
- `memory.recent` sorted by file mtime, which every checkout, clone and migration resets.
- The menu came from the ontology and the counts from the graph, so they disagreed: an inline
  kind (`employment`) had counts and no row.

And a kind default the file leaves out was queryable (the indexer records it) but invisible
on `entity_read`: a `status=new` query matched an entity whose read showed no status.

## What Changes

- `entity_read` links: a child (`contained_in`) is never listed in `backlinks`, only counted;
  each direction lists at most 20 distinct refs, sorted; `link_counts` (keyed
  `in|out:<type>:<edge_type>`) appears whenever a list is incomplete. A child that also
  mentions its parent is listed for the mention.
- `entity_read` body budget: a body over 24K characters returns its lead and an `outline`
  (`{id, heading, level, chars}`), with `meta.truncated`. `section=<id>` reads one part,
  `section="*"` the whole body; a heading-poor body splits into `lines:A-B` parts. Outline ids
  are body-wide, so any id from any outline reads back. An unknown id is refused with reason
  `unknown_section` and up to 20 ids as a hint.
- Defaults on read: `entity_read` shows the effective fields, each default the file leaves
  out filled in, and names those in `meta.defaulted`. `effective_fields()` is the one place a
  default becomes a value, shared with the indexer. `entity_update` drops a defaulted field
  sent back with its default value, so a read sent back unchanged still writes nothing. A
  version conflict's `current` carries the effective fields too.
- `intro` `user` says which answer it is: `ok` (the profile kernel: ref, name, aliases, body),
  `fallback` (no kernel, one person tagged `self`: its ref and title only), or `missing`; a
  `fix` naming `entity_create` comes with anything but `ok`.
- `intro` `memory.recent` orders by the graph's `updated` stamp (ties by uri), each row
  carrying it; derived inline nodes are neither listed nor counted.
- `intro` menu: every registered kind keeps its row and gains `count`; inline kinds are
  counted under their owner as `items`; kinds with no entity are also named in `empty`.

## Capabilities

### New Capabilities

### Modified Capabilities
- `entity-crud`: budgeted body with outline and sections; links capped and counted, children
  never listed; defaults shown on read and not written back.
- `read-enrichers`: the meta envelope may carry `defaulted` and `truncated`.
- `discovery-handshake`: `user` status and fix; recent by the `updated` stamp; menu rows
  carry counts and inline items; `empty`.

## Impact

- New `core/sections.py`; `core/schema.py` (`effective_fields`); `routers/entity.py`,
  `routers/_entity_helpers.py`, `routers/meta.py`; `services/discovery.py`;
  `services/graph_indexer.py`; `services/graph_store.py` (`recent_nodes`); `wire/models.py`
  (`OutlineEntry`, `EntityRead.link_counts/outline`, `UserSection` status shape, `RefTitle`,
  `InlineCount`, `TypeLine.count/items`, `RecentEntity.updated`, `IntroResult.empty`).
- Additive on the wire, no rename. `entity_read` grows a `section` input; `UserSection` gains
  fields. Callers that read every backlink of a container must page children through
  `graph_query(parent=...)`.
- Cost: `entity_read project/55` on the bench 91,359 → 3,100 B; `meta_intro` L0 4,679 →
  5,365 B; `list_tools()` 22,247 → 24,063 B (+1,816; wire-v2 pays it back by dropping
  `stats.per_type` and `memory`).
- Bench: new q04 (`read project/55` ≤ 30,000 B) and q04b (`section: status` ≤ 6,000 B) pass;
  `CAPABILITIES` gains `read-budget` and `defaults-visible`.
