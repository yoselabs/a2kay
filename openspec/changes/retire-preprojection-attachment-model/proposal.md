# Retire the pre-projection attachment model

## Why

`attachment-projection` replaced the in-process `upload` verb + `conversion`
block with asynchronous, per-kind projection, and `surface-hardening` reshaped
`download` (resource_link + 1 MiB ceiling + `fetch_resource`). Both changes
authored their deltas in *new* capabilities (`entity-attachments`,
`resource-retrieval`, `attachment-pipeline`, `mcp-surface`) but never removed the
requirements they superseded. The result is spec-baseline drift: several baseline
specs still describe a verb (`upload`) and a type (`raw_signal`) that no longer
exist in the code, and one requirement still claims `download(format="link")`
returns `not_implemented` when it now returns a `resource_link`.

Concretely, verified against the shipped code (`src/a2kay/routers/entity.py`,
`bootstrap/install.py`):

- The `raw_signal` bootstrap type is dead. `upload` was its only creator; with
  `upload` gone, nothing creates it. It ships as a vestigial twin of `artifact`
  (its template even carries the removed pre-projection `conversion:`
  frontmatter block). Backlog already flagged it for removal.
- `entity.upload` no longer exists (`grep 'def upload' src` = 0). Its ingest role
  moved to `create(file=)` / `update(file=)` (only inline bytes — the old
  `path` mode was dropped), owned by `entity-attachments`.
- `download` now honors `format="link"` (resource_link) and enforces the 1 MiB
  wire ceiling, owned by `entity-attachments` + `resource-retrieval`.

Leaving these stale requirements in the baseline is a landmine: the next
spec-driven change reads `entity-crud`'s "Upload attachment creates stub plus
binary" and treats a removed verb as live.

## What Changes

Remove the last traces of the pre-projection attachment model from **code** and
reconcile the **spec baseline** to the shipped surface. No behavior changes — the
code already reflects the target; this deletes dead code and makes stale specs
tell the truth.

**Code**

- Remove the `raw_signal` bootstrap type: delete `ontology/raw_signal.yml` +
  `templates/raw_signal.md`, drop it from `BOOTSTRAP_TYPE_NAMES` (10 → 9), and
  drop the `raw_signal` `allowed_relation` from `project.yml` + `research.yml`.
- Fix the bootstrap count in the four tests + one docstring that assert `10`.

**Specs** (reconcile to shipped reality — verified against code, coverage of the
removed requirements confirmed present in `entity-attachments` /
`resource-retrieval`)

- `bootstrap-ontology`: 10 → 9 types; drop `raw_signal` from the type list,
  `project`/`research` `allowed_relations`, and the "Timeline, …, patterns"
  requirement; correct the stale `artifact` bullet to the shipped projection
  shape (`artifacts/`, `projection: source_role`, no `conversion` block).
- `validation-service`: drop `raw_signal` from the composition-permits scenario.
- `entity-crud`: REMOVE the superseded `Upload attachment creates stub plus
  binary` and `Download returns binary` requirements (owned now by
  `entity-attachments`).
- `audit-log`: remap the binary-redaction requirement from the removed
  `entity.upload` to `create(file=)` / `update(file=)`, which now carry the
  bytes — redaction intent preserved on the live verbs.
- `vault-search`: drop the removed `convert` + `upload` from the incremental
  index-update verb list.

## Non-goals

- `next_id` (surface-reconciler's other stale requirement) — an orthogonal
  removed verb (id allocation, folded into create per ADR 0032) with a different
  theme. Backlogged as a separate spec-reconciliation item, not touched here.
- No change to any live verb's behavior, signature, or surface.
