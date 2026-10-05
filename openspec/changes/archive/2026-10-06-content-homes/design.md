## Context

`docs/research/mcp-feedback/08-content-remediation.md` (E3, E4, E5, E7 and steps 1–7) and
`02-time-and-order.md` §5.4 item 8 / §5.5. The typed index and per-kind `time:` keys are
already on main (typed-index-and-order), so domain dates lifted into declared `datetime`
fields are queryable as soon as they are written.

## Goals / Non-Goals

**Goals:** declare the homes; a store primitive for restoring `created`; doctor checks that
count what the lift must clear; a lift that can be reviewed before anything is written.

**Non-Goals:** alias resolution in addressing arguments (E1, mcp-wire); removing lifted keys
from `extra.k_frontmatter` (step 13); profile, employment, KB docs, status, attachments
(steps 8–12); merging duplicates (the lift proposes survivors; a person picks).

## Decisions

### D1. Attendees are three link fields; `participants` stays text

`people`, `companies`, `projects` on `call` become link lists, so the generic edge rule makes
each a typed edge (`edge_type` = field name) and `backlinks_of person/N` finds the calls.
`participants` keeps the transcript's speaker labels: a label is what was heard, a link is
what it was matched to. `link[company]` in the kernel pack is legal without a `company` kind
(signal's `attributed_to` already does it); the value then stays a pending edge.

### D2. `restamp` writes stamps only

`restamp(ref, *, created=None, updated=None)` sets the stamps it is given and nothing else:
no validation re-run (the content did not change), no `updated` bump unless one is given. It
reports the path to the write scope and refreshes the indexes like any store write, so the
watcher sees its own write and does not stamp it as a hand edit. It is a store method, never
a verb: the routers do not call it and no surface lists it. Both stores implement it.

Because every `entity.update` sets `updated` to now, `--apply` restamps `updated` back to the
value it had before the lift's update (02: a maintenance pass is not a content change).

### D3. Doctor content checks are pure functions over the walked entities

The doctor already reads every file. The checks take the list of entities it parsed plus the
schemas, and return findings; `services/content_checks.py` holds them so the lift reuses the
duplicate grouping. Severity `warn` by default (per-kind `validation_overrides` apply).

- `title_missing`: title absent or blank.
- `title_markup`: title contains `[[`, `](` or `|`.
- `path_link`: a markdown link in prose (code masked) whose target ends `.md` (optionally
  `#anchor`) and is not a URL.
- `link_label_mismatch`: `[[type/id|label]]` (body or link field) whose label shares no word
  with the target's title, aliases or id; a label that names a different entity's title or
  alias is the C2 case it exists for.
- `duplicate_entity`: two entities of one kind under one parent with the same normalized
  title, or the same non-trivial body (≥ 200 characters after whitespace collapse).
- `known_key_in_extra`: a key in `extra` or `extra.k_frontmatter` that is a declared field of
  the kind and whose declared value is empty or different. Provenance keys never count.

### D4. The lift plans in memory, from files, and writes only on `--apply --step`

The plan is one pass over `iter_entities` (zero-write) plus the K tree and one
`git log --reverse --name-status` of the K repo; it never builds the server components, so it
takes no owner lock and writes no derived file. Steps share the pass: (c) feeds call titles
in (d), (a) aliases feed (f) link resolution.

- **(a) aliases.** research → `R<n>` and `R<nnn>`; project → `P<n>`/`P<nnn>`; the number is
  `k_frontmatter.id` (a code-shaped `R123` id has its prefix stripped), else the K folder's
  number. A claim with `k_claim.id` under a coded research → `R<n>#<claim id>`. A self-typed
  id (`S257`, `H020`) → bare and under its nearest coded owner (`P160:S257`); the bare form
  survives only where unique, which the collision rule decides. K's own
  `k_frontmatter.aliases` are lifted as they are. The K folder name (`160-acme-rollout`) is
  added too (08 D1). An alias another entity already answers to, or that two entities would
  both get, is a collision: reported as refs, never written. `#` reads as a heading anchor in
  Obsidian; the form is kept because K prose cites claims that way.
- **(b) dates.** `created` ← K git first-add of `k_source` (rename-chained; a folder is the
  earliest file under it), else `k_frontmatter.created`; git wins over frontmatter (08 D7),
  disagreements over a day are counted, and dates equal to the K root commit are counted as
  floors. Proposed only when it moves `created` by more than a day. Declared domain dates
  are filled only when empty: decision `date` ← `decided`, `date`, `created`, else a body
  `Date:` line; signal `date` ← `observed`, `date_observed`, `date`; capture `arrived_at` ←
  `created`, `date`, else the K add date; journal `date` ← the id's trailing `YYYY-MM-DD`.
- **(c) attendees.** `k_frontmatter.participants`/`people` → `people`, `projects`/`project` →
  `projects`, `companies` → `companies`. K wrote entries as `{email, name, present}`
  (transcript participants) and `{name, slug, confidence}` (an enricher's match, `slug` the K
  folder); each is matched exactly (title or alias, via `resolution_key`) by `slug`, then
  `name`, then `email`, with the aliases step's proposals already counted as names. A
  participant marked not present, or a match under 0.5 confidence, is skipped and counted
  (and how many of the skipped would have matched). Unmatched and ambiguous entries are
  counted, listed by call ref only.
- **(d) titles.** Only where the current title is the slug or stem derivation (a hand title
  is left alone): research/project ← `k_frontmatter.name`/`title` without its numbering, else
  the body H1 without its `R189:`/`P160 —` prefix; call ← `Call YYYY-MM-DD HH:MM` + ` · ` +
  the first linked project or up to two people; journal ← date + ` — ` + first heading that
  is not a template section, else the date; an empty title elsewhere ← first H1.
- **(e) duplicates.** Groups of the doctor's `duplicate_entity` plus same `k_source` with the
  same normalized title. Survivor: more backlinks, tie → older id (numeric order, then
  `created`). Report only; projects sharing a reused K code are collisions in (a), not
  duplicates.
- **(f) dead links.** `[label](../x/readme.md)` in prose, resolved against the entity's
  `k_source` to a K path, then to the one entity whose `k_source` is that path or its folder,
  becomes `[[type/id|label]]`. Unresolved ones are counted.

The report names refs (`type/id`), field names and counts; never a body, a name or a
folder slug (slugs carry names). It is written where `--report` says, outside a repo.

## Risks / Trade-offs

- A vault whose `.a2kay/ontology` still types attendees as strings would index the links as
  generic `references`; the attendees apply step refuses until the vault ontology declares
  the links.
- Restamping `updated` after an update hides the migration edit from `-updated` order; git
  keeps it.
- Git first-add for a renamed path relies on rename detection; an undetected rename makes
  `created` the rename date — later than the truth, never earlier.
