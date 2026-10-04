# Spike: read size, visible defaults, intro orientation

Status: spike, 2026-10-04. Branch `spike/read-size` (commits `f7e96bb` + follow-up, on top of
`spike/mcp-feedback-bugs` + `bench/cold-vault-slice-1`), worktree
`.claude/worktrees/agent-afca9e947bf8b03bb`. Not pushed. Additive on today's `entity_read` /
`meta_intro`; no wire rename. `make check` green (2035 passed, 6 xfailed).

## What landed

| piece | source | where |
| --- | --- | --- |
| links: `contained_in` never in `backlinks`, dedupe by ref, cap 20 each way, `link_counts` keyed `in\|out:<type>:<edge_type>` | 05 §4.2 | `routers/entity.py` `_links` |
| body budget 24K: lead + `outline {id, heading, level, chars}` + `meta.truncated`; `section=<slug>`, `lines:A-B`, `"*"`; unknown id → `unknown_section` + 20-id hint | 05 §4.1 | `core/sections.py`, `routers/entity.py` `_body_view` |
| defaults on read: effective values + `meta.defaulted`; one `effective_fields()` shared with the indexer | 04 §4.4 | `core/schema.py`, `graph_indexer._defaults` |
| intro `user`: kernel → `ok`; self-tagged person → `fallback` (ref + title only); neither → `missing`; `fix` names `entity_create` | 06 §4.1 | `services/discovery.py` `user_section` |
| `memory.recent` by graph `updated` desc (ties → uri), derived inline nodes excluded from list and `recent_total` | 06 §2 (O3) | `GraphStore.recent_nodes`, `memory_section` |
| menu ⋈ counts: `count` per row, inline kinds as `items` under owner, `empty` list | 06 §4.3 | `catalogue_section` |

## Measurements (cold vault, `pack=k`, fastmcp in-memory client)

```
                               before    after    delta
entity_read project/55 (90K)   91,359    3,100   -88,259 B
entity_read research/126        1,233      923      -310 B   (children counted)
entity_read person/17             557      591       +34 B   (defaults shown)
meta_intro (L0, default)        4,679    5,365      +686 B
list_tools()                   22,247   24,063    +1,816 B
  entity_read                   1,016    1,713      +697   (descr +197, input +79, output +417)
  meta_intro                    6,608    7,727    +1,119   (output schema only)
```

- `meta_intro` delta by section: `user` +281 (status + fix text), `memory` +175 (`updated`
  stamps), `ontology` +244 (`count` per row), `empty` +37.
- `list_tools` is above 05's ~0.8 KB estimate. Trimmed once already (model docstrings moved to
  comments: a docstring is output schema every session pays). The rest is real fields. wire-v2
  pays it back by dropping `stats.per_type` (now a duplicate of row counts) and `memory`.
- Real vault `project/155` not measured (no real data). Per 05 §2 its body is 21K < 24K, so it
  reads whole and the 1,344 child backlinks collapse to count keys: expect ~22K, from 89.7K.

## Benchmark contracts

```
            before            after
passed      15                17   (+ q04_read_big_project, q04b_read_one_section)
xfailed     6                 6
XPASS       -                 none
```

- New cases: `q04_read_big_project` (`read project/55`, ≤ 30,000 B, now 3,100) and
  `q04b_read_one_section` (`section: "status"`, ≤ 6,000 B). Both need `[read-budget]`.
- `CAPABILITIES` += `read-budget`, `defaults-visible`. q09 stays xfail on `sort, domain-time`,
  so no passing contract case exercises `defaults-visible` yet; router tests cover it.
- **p05 near-miss.** Ordering by `updated` first made `p05_intro_manifest` XPASS by accident:
  every cold-vault node carries one migration stamp, the uri tiebreak put `artifact/*` first, and
  the sensitive sources fell off the list. Not a sensitivity fix. Fixed the fixture, not the
  ratchet: the six sensitive sources now also carry the newest `updated`, and
  `test_fixture_shape` asserts it. p05 is xfail again for its real reason.

## Decisions taken inside the spike

- **Menu keeps every registered kind as a row** (06 says rows = count > 0). A fresh vault routes
  by `when_to_use`; dropping zero rows would empty the menu there and break the L0 tests. `empty`
  is therefore a duplicate list of names (37 B on the cold vault).
- **`link_counts` appears whenever any child exists**, not only when the 20-cap bites — 05's
  `project/155` example (1 mention + 8 count keys) needs that. It counts every link, both ways.
- **A child that also mentions its parent is listed** (for the mention). Outgoing is not filtered.
- **h1-first bodies.** A body that is `# title` + `##` sections has no lead; the view descends
  into the one top heading: body = title line, outline = its subtree. Pinned by a test.
- **Read round-trip vs explicit default.** `entity_update` drops a field that is defaulted on disk
  and sent back with its default value, so the existing "read sent back unchanged writes
  nothing" contract holds. Cost: `update(status="new")` on an entity defaulted to `new` no
  longer persists the literal (04 §4.4 says it should). Same effective value either way.
- `version_conflict`'s `current` carries the effective fields too (same shape as the read).
- **Outline ids are body-wide.** A section's own outline names each heading as the whole body
  does (second `### Notes` stays `notes-2`), so any `id` copied from any outline reads back.

## Known limits / not done

- Search chunker still uses its own heading regex; search hits carry no `section` id (05 §4.4).
- `profile.yml` kernel fields (`role`, `employer`, `location`, `focus`) not added; `ok` returns
  title, aliases, body text only. No server `instructions` owner line (06 §4.4).
- `updated` on the real vault is the migration stamp on nearly every node, so `recent` is now
  deterministic but still not meaningful until the time model lands.
- No `map`/routes, no lifecycle classes, no `kay://` section resource, no doctor finding.
- Outline is folded at 200 rows by dropping the deepest level; untested beyond unit level.

## Productionising

Fold into mcp-wire-v2 per 05 §4.8 and 06 §4.6: `read(ref, section?)`, `EntityRead` gains
`outline?`/`link_counts?`, `meta.truncated`/`meta.defaulted`; `IntroResult.user` reshaped,
`stats.per_type` folded into row counts. The links change (§4.2) can ship alone first.
