## Context

See proposal.md for why. Current state this design works from (commit 7add8c4):

- A link field value is a string. `validation._link_values` walks link fields (and inline items)
  and `_check_links` refuses any value not written `[[…]]` (`link_format`), then resolves it
  unscoped to check the kind (`link_target`).
- The indexer re-parses the same strings: `graph_inline_index.link_values` / `emit_link` and
  `graph_edge_rules.wikilink_anchor` decide `wikilink` vs `frontmatter_ref` from the syntax, and
  `emit_ref` keys the edge with `core.uri.resolution_key`.
- `GraphStore.resolve(text, kinds=...)` matches `node_key` (`core.uri.node_keys`: `type/id`, id,
  title, aliases, legal name) and binds only on exactly one match (ADR 0006, 0039).
- `link_names.resync_link_names` rewrites stale `[[anchor|name]]` display text in bodies only.
- The file store indexes synchronously after every write (`services/files/store.py` →
  `IndexSet.apply`), so the graph reflects every committed write before the next verb runs.
- `entity-is-fields-and-meta` (prerequisite) makes the domain entity `type · id · parent · fields ·
  body · meta`, with only `services/files` knowing a frontmatter mapping exists. This change fills
  the values of link fields inside `fields`.

ADRs in force: 0030 (anchor is `type/id`, name is display sugar, no export), 0032 (numeric ids are
padding-insensitive), 0038 (links are declared in the ontology), 0039 (an edge is a reference as
written; a namesake unbinds a name-only reference).

## Goals / Non-Goals

**Goals:**
- One domain value for a link field; wikilink syntax exists only in the file codec and in body text.
- A link the agent names unambiguously is stored anchored on `type/id`, so rename, move and
  namesakes cannot change what it points at.
- Ambiguity is reported at write time, when the agent can still fix it.
- Every spelling an existing file holds keeps parsing and indexing.

**Non-Goals:**
- Renaming wire envelopes (`frontmatter` → `fields`, `kay://` → `type/id` addresses, dropping
  `path`): `mcp-wire-v2`.
- Error codes as a class attribute: `error-catalogue` (archives next). Here `ambiguous_ref` is
  the current validation error with `details.reason = "ambiguous_ref"`; the catalogue keeps
  that name as its code. A wrong-kind link is the validation finding `link_target` (check
  name, unchanged); the catalogue gives the refusal the code `link_target_kind`.
- Rewriting body mentions into anchored form, or any vault-wide migration.
- Making Obsidian resolve `[[company/85|Acme]]` (ADR 0030 accepted that; not reopened).

## Decisions

### D1 — `Link(ref, text)` is the domain value

`Link` is a frozen value in `core`: `ref: EntityURI | None`, `text: str`. `ref` is the target when
known; `text` is the display text (the target's title when bound, what was written when waiting).
A link field holds a `Link` or a list of them; an inline item's link fields likewise. `core`
also holds the two pure functions over it: parse a stored value, render a `Link` to its stored
form. Only `services/files` calls them for fields (render on write, parse on read), so validation,
the indexer and the router receive `Link`s.

- Why a value, not a string: three modules each re-derived "is this a link, what does it name"
  from syntax, and they had to agree by convention.
- Alternative: keep strings and share one helper. Rejected — the helper is still syntax every
  consumer must call, and the wire would still leak it.

### D2 — On disk a bound link is `[[type/id|Title]]`; a waiting one is `[[text]]`

- Bound: `[[<type>/<id>|<title>]]`, `id` canonical (ADR 0032), `title` the target node's title at
  write time. A target with no title renders `[[<type>/<id>]]`. `|`, `[` and `]` in a title are
  replaced by a space in the display part (Obsidian has no escape for them).
- Waiting: `[[<text as written>]]` — a name stays a name, a `type/id` for a missing entity stays
  `[[type/id]]`.
- Why id-anchored: the `type/id` key is unique, so a rename (title), a move (path) or a namesake
  (ADR 0039's unbind rule) cannot change the target. A name-only `[[Acme]]` in a field unbinds the
  moment a second Acme appears in the field's accepted kinds.
- Why keep the title: the file stays readable to a human and to Obsidian's link text; resync keeps
  it current (D6).
- Known and accepted: Obsidian shows `[[company/85|Acme]]` as an unresolved link (no file of that
  name). Pre-existing per ADR 0030.

### D3 — Write-time resolution

The entity write path turns each incoming link field value into a `Link` before validation.
Accepted input spellings, per value:

| Input | Read as |
|---|---|
| `"company/85"`, `"company/085"` | explicit `type/id` (type must be a registered kind) |
| `"Acme"`, `"Acme Co"` | a name |
| `"[[company/85\|Acme]]"`, `"[[Acme]]"` | the anchor inside; display part ignored |
| `{"ref": "company/85", "title": …}` | explicit `type/id` (what a read returns, round-tripped) |
| `{"ref": null, "title": "Acme"}` | a name |

Resolution runs `GraphStore.resolve` scoped to the kinds the field accepts (`link[any]`: all):

- explicit `type/id` that exists in scope → bound;
- name with exactly one match in scope → bound, `text` = that node's title;
- name with several matches in scope → the write is refused: `ambiguous_ref`, `details.field`,
  `details.text`, `details.candidates = [{ref, title}, …]`; nothing is written;
- no match in scope, exactly one match outside it → `link_target` (the current refusal, kept);
- otherwise → waiting, `Link(ref=None, text=<as written>)`, stored per D2. A forward reference is
  how notes get written (ADR 0038).

A string with a slash whose prefix is not a registered kind is a name (`"R&D/Ops"`).
Resolution happens once, in the service that owns the write, before `validate_entity`; the graph
is current because the store indexes synchronously on every write.

### D4 — Read shape `{ref, title}`

A link field value reads as `{ref, title}`. `ref` (spelled `type/id`) is the edge's current target
in the graph — not the anchor in the file — so a link anchored at a deleted entity reads `ref:
null`, and a name-only link that has since bound reads its target. `title` is the target node's
title when bound, else the text as written. This makes the read agree with backlinks and walks,
which already read the graph. A list field reads as a list of these. Inline items' link fields
read the same way.

### D5 — Validation and the indexer consume `Link`

- `link_format` (block) now means "this value cannot be read as a link": not a string, a mapping
  or a list of them; empty; or unbalanced brackets. A bare name is not a `link_format` finding.
- `link_target` (block) checks the `Link`'s bound `ref` against the field's accepted kinds; the
  explicit-anchor case is checked even when validating a file (`validate_vault`).
- The indexer emits one edge per `Link`, named after the field, keyed by `resolution_key` of the
  ref's `type/id` when present, else of `text`. Origin is `wikilink` for a value stored `[[…]]`,
  `frontmatter_ref` for a bare value in an old file — the codec reports which, so old bare values
  stay out of broken-ref reports as today. Edge keys for anchored links are unchanged, so no graph
  schema bump.

### D6 — Resync covers fields and inline items

`resync_link_names` walks each entity's link fields (top level and inline items) as well as its
body. A bound `Link` whose `text` differs from the target's current title is re-rendered with the
title; the anchor never changes. Waiting links are left alone. Still operator maintenance, never on
the write path, idempotent, and it writes through the store.

### D7 — Body mentions stay `[[…]]`; the write reports unresolved ones

The body is prose the agent authors; `[[Acme]]` there stays the syntax (graph mention, code spans
excluded as today). After a create or update indexes, the result carries `unresolved_mentions:
[{text, candidates}]` — each body mention of this entity that binds to nothing (`candidates` empty)
or to several (`candidates` = `[{ref, title}]`). It is information, never a refusal: a forward
mention is normal.

### D7a — A name-only link is anchored only when a2kay writes its entity

Decided by the owner (2026-09-29). a2kay rewrites a name-only field link (`[[Acme]]`) to the
anchored form (`[[company/85|Acme]]`) only when it writes that entity itself: a `create` or
`update` through a2kay. On such a write every link field value — the ones the caller sent and
the ones already in the file — goes through D3 resolution and is rendered per D2, so agent input
is always stored anchored when it binds. A value already in the file that the caller did not send
and that binds to several candidates or to none stays as written; only the caller's own input is
refused with `ambiguous_ref`.

a2kay never rewrites a file nobody is writing through it:

- no background or eager anchoring pass;
- no rewrite of a file the watcher saw edited by hand — the owner may be typing in Obsidian;
- resync (D6) updates the display text of already-anchored links only and never anchors a
  name-only one.

The existing vault gets one supervised anchoring pass in the vault migration (bead a2kay-e2l),
outside this change.

- Why only on an a2kay write: that write already rewrites the file and runs resolution, so
  anchoring there adds no new writer and no binding the write path does not already decide.
  A background rewrite would race the owner's editor and commit bindings nobody asked for.
- Alternative: anchor on resync. Rejected — resync would write bindings no agent confirmed, into
  files nobody is editing through a2kay.

### D8 — A reader over source accepts every spelling

AGENTS.md §2: the file codec parses every form a vault holds: `"[[company/85|Acme]]"`,
`"[[company/085]]"`, `"[[Acme]]"`, `"[[Acme|Acme Co]]"`, a bare `Acme` or `company/85` (old files),
and an unquoted YAML `[[Acme]]` — which YAML loads as a list holding a list holding `"Acme"` — for
a scalar or a list field. None of these is rewritten on read; a file changes only when that entity
is written or resynced.

### Rejected

- **The agent authors wikilinks** (today). Syntax is storage; agents mis-bracket, and a name-only
  `[[Acme]]` looks bound but unbinds on a namesake.
- **Store names, resolve only at read time.** The stored value is then the ambiguous one: a read's
  answer flips when an unrelated namesake is created (ADR 0039), and ambiguity surfaces after the
  write, when the agent that meant one Acme is gone.

## Risks / Trade-offs

- [An out-of-band file not yet reconciled is invisible to resolution] → the link is stored waiting
  as written and binds when the watcher indexes the file (name-only binding, D4 read reflects it).
- [Name-only links in hand-edited fields remain exposed to namesakes until their entity is next
  written through a2kay] → by design (D7a, ADR 0039); the vault migration (bead a2kay-e2l) anchors
  the existing vault once, supervised; an agent that knows the target writes `type/id`.
- [Titles with `|` or `]]` lose those characters in the display part] → display text only; `title`
  on read comes from the node.
- [Existing callers send `[[…]]`] → still accepted (D3), so the break is on read shape only.
- [Read now depends on the graph for link values] → the store indexes on write; a missing graph row
  reads `ref: null` with the file's text, never an error.

## Migration Plan

No data migration in this change. Old field spellings parse (D8). A name-only field link that binds
uniquely is re-rendered anchored the next time its entity is written through a2kay (D7a);
`admin.resync_link_names` refreshes display names of anchored links. The one supervised anchoring
pass over the existing vault belongs to the vault migration (bead a2kay-e2l).
Rollback: revert the code; `[[type/id|Title]]` is already a form the old reader accepts.
