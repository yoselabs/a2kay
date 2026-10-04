## Context

`05-read-granularity.md` §4.1–4.2, `04-loud-closed-world.md` §4.4 and `06-orientation.md`
§2, §4.1, §4.3 designed these; a spike built them additively on today's `entity_read` and
`meta_intro`. mcp-wire-v2 later folds them into `read(ref, section?)` and the v2 intro.

## Decisions

### D1. Children are counted, never listed

A container's children were the bulk of a big read, and they are what `graph_query(parent=)`
pages. So a source whose only edge into the entity is `contained_in` is never a backlink; it
counts under `in:<type>:contained_in`. A child that also mentions its parent is listed for
the mention. Outgoing is not filtered. `link_counts` appears whenever any list is incomplete
(any child, or a cap bitten), counting every link both ways, so `project/155` reads as one
mention plus count keys.

### D2. Budget, lead and body-wide outline ids

`core/sections` slugs headings GitHub-style, deduplicated in document order. A body within
24K characters returns whole. Above it: the lead (text before the first heading) plus an
outline. A body that is `# title` plus `##` sections has no lead; the view descends into the
one top heading. A body with too few headings splits at blank lines into `lines:A-B` parts.
A section over budget recurses the same way. An outline's ids are those of the whole body
(a second `### Notes` stays `notes-2` inside its section's outline), so any id from any
outline reads back. The outline folds at 200 rows by dropping its deepest level.

### D3. One place a default becomes a value

`effective_fields(fields, schema)` returns the fields with each declared default the entity
left out, and the names it filled; absent is `lean_wire.is_empty`, so `0` and `False` are
authored. The indexer and the read both call it, so a query and a read cannot disagree.

Round trip: `entity_update` drops a field that is defaulted on disk and sent back with its
default value, so the "read sent back unchanged writes nothing" contract holds. The cost:
`update(status="new")` on an entity defaulted to `new` does not persist the literal (04 §4.4
says it should); the effective value is the same either way.

### D4. `user` never returns a bare null

Order: the profile kernel (`ok`); else exactly one person tagged `self`, shown by ref and
title only, since its body and other fields may be sensitive (`fallback`); else `missing`.
`fix` names `entity_create(type="profile", id="me", ...)` and says to ask the owner first.

### D5. Recent by the server's stamp

`GraphStore.recent_nodes` joins the `updated` prop and orders by it, newest first, missing
last, ties by uri; derived inline nodes are excluded from the list and from `recent_total`.
It orders by the stamp's text, which a2kay writes in one UTC form; a hand-written offset is
not normalised (the typed `t_lo` column could do that, but a stamp set without its typed
value would then sort last).

### D6. The menu keeps every kind

06 wanted rows only for kinds with entities. A fresh vault routes by `when_to_use`, and
dropping zero rows would empty its menu, so every registered kind keeps its row with `count`,
and `empty` names the zero ones (a duplicate list, 37 B on the bench vault).

## Measurements (bench cold vault, `pack=k`, in-memory fastmcp client)

```
                               before    after    delta
entity_read project/55 (90K)   91,359    3,100   -88,259 B
entity_read research/126        1,233      923      -310 B   (children counted)
entity_read person/17             557      591       +34 B   (defaults shown)
meta_intro (L0, default)        4,679    5,365      +686 B
list_tools()                   22,247   24,063    +1,816 B
```

## Bench note

Ordering `recent` by `updated` first made `p05_intro_manifest` XPASS by accident: every
cold-vault node carries one migration stamp, the uri tiebreak put `artifact/*` first, and the
sensitive sources fell off the list. The fixture was fixed, not the ratchet: the sensitive
sources now carry the newest `updated`, and `test_fixture_shape` asserts it.

## Not done

- Search hits carry no `section` id; the chunker keeps its own heading regex.
- `profile` kernel fields (`role`, `employer`, `location`, `focus`) and the server
  `instructions` owner line.
- `updated` on the real vault is the migration stamp almost everywhere, so `recent` is
  deterministic but not yet meaningful.
- No `map`/routes, lifecycle classes, `kay://` section resource or doctor finding.
