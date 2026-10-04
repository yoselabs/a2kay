## 1. Tests first

- [x] 1.1 Sections: slugs deduped in order, subtree to the next peer, outline level and chars, `lines:A-B` parts, budgeted view of short, long, h1-first and heading-less bodies, body-wide ids (`tests/core/test_sections.py`)
- [x] 1.2 Read links: children counted not listed; `link_counts` absent when lists are complete; backlinks capped at 20, sorted, counted by type and edge; a child lists its parent as outgoing
- [x] 1.3 Read body: short body whole; long body is lead + outline with `meta.truncated`; `section` returns that section; `"*"` the whole body; heading-poor body falls back to line parts; unknown section refused with a hint
- [x] 1.4 Defaults: a left-out default is shown and listed in `meta.defaulted`; an authored value is not marked
- [x] 1.5 Intro user: `ok` from the kernel; `fallback` to the self-tagged person by ref and title only; `missing` with the fix
- [x] 1.6 Intro recent: by the graph's `updated`, not mtime; derived inline nodes skipped
- [x] 1.7 Intro menu: rows carry counts, inline items under their owner, zero kinds in `empty`
- [x] 1.8 Bench q04 and q04b; the fixture's sensitive sources carry the newest `updated`

## 2. Implementation

- [x] 2.1 `core/sections.py`
- [x] 2.2 `core/schema.effective_fields`, used by the indexer and the read; `_without_unchanged_defaults` on update; effective `current` on a conflict
- [x] 2.3 `EntityRouter.read(section=)`: `_body_view`, `_links`; wire `OutlineEntry`, `link_counts`, `outline`
- [x] 2.4 `discovery.user_section` status/fix; `memory_section` via `GraphStore.recent_nodes`; `catalogue_section`
- [x] 2.5 Wire `UserSection`, `RefTitle`, `TypeLine.count/items`, `InlineCount`, `RecentEntity.updated`, `IntroResult.empty`
- [x] 2.6 Bench `CAPABILITIES += {read-budget, defaults-visible}`
- [x] 2.7 `make check` green; `openspec validate read-size-and-defaults --strict`
