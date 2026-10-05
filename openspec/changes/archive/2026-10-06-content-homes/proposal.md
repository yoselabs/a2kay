## Why

The K migration kept "nothing lost" by parking every fact a kind did not declare in
`extra.k_frontmatter` (`docs/research/mcp-feedback/08-content-remediation.md` §2). `extra` is
never an edge and never a queryable property, so the facts K was navigated by became
invisible: the owner's codes (`R189`), real names, attendees, domain dates, a research's
one-paragraph answer. Titles fell back to folder slugs and file stems; `created` is the
migration's clock, not the note's. `a2kay doctor` reported none of it (04 §4.6, G3).

The fix is not a cleanup script: declare homes, lift values into them, and add doctor
checks that keep `extra` from becoming a hiding place again.

## What Changes

- **Homes (kernel and k packs).** `call.people`, `call.companies`, `call.projects` become
  `list[link[person]]`, `list[link[company]]`, `list[link[project]]`; `participants` stays the
  transcript's speaker labels (`list[string]`). `research` gains `verdict: string` and
  `tags: list[string]`; `project` gains `tags: list[string]`. The `time:` keys 02 asks for
  (call, capture, decision, journal, signal, register_item, source) already shipped with
  typed-index-and-order and are pinned here by a test.
- **`restamp`.** `EntityStore.restamp(ref, created=, updated=)` writes the two stamps and
  nothing else, inside the caller's write scope, refreshing the indexes. Migration-only: no
  verb exposes it, and `created` stays refused as a field on every write verb.
- **Doctor content checks** (warn): `title_missing`, `title_markup`, `path_link`,
  `link_label_mismatch`, `duplicate_entity`, `known_key_in_extra`. Each is a finding counted
  in the report's `summary`; generic, no kind named in engine code.
- **`a2kay-migrate lift`.** Reads the vault and the K archive (and the K git log, read-only)
  and writes a report: (a) codes and folder slugs → `aliases`, with collisions;
  (b) domain dates out of `extra.k_frontmatter`, `created` from the K git first-add;
  (c) call attendees → the link fields; (d) titles from K `name` / H1 instead of slugs;
  (e) duplicate candidates with a proposed survivor; (f) `../x.md` links → anchored links.
  Each step prints counts and a sample of ten changes as refs and field names. Without
  `--apply` it writes nothing; `--apply --step <s>` writes one step through the entity verbs
  (and `restamp`) as one commit.

## Capabilities

### New Capabilities

### Modified Capabilities
- `bootstrap-ontology`: call attendee link fields; research `verdict`/`tags`; project `tags`.
- `entity-crud`: a migration-only restamp of `created`/`updated`.
- `validation-service`: six doctor content checks.
- `migration-delta`: the content lift, dry run first.

## Impact

- Packs: `kernel/ontology/call.yml`, `kernel/ontology/research.yml`, `kernel/ontology/project.yml`,
  `k/ontology/research.yml`, `k/ontology/project.yml`. A vault's own `.a2kay/ontology` copy is
  not touched: the lift reports when the vault's `call` still types attendees as strings, and
  `--apply --step attendees` refuses until it is updated (`a2kay ontology update`).
- Code: `services/entity_store.py`, `services/files/store.py`, `services/entity_store_memory.py`,
  `core/schema.py` (`CheckName`), `services/validation.py` (severities),
  new `services/content_checks.py`, `routers/graph.py` (doctor), new
  `services/migration/lift.py`, new `cli/migration_lift.py`, `cli/migrate.py`.
- No wire change; no MCP tool added.
