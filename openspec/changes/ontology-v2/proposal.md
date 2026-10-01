## Why

The K migration is about to move ~5,000 more files into the vault, and the kinds they land in overlap: one sentence ("Acme has 400 staff") fits a statement, a signal or a claim; `scoping_doc`, `artifact` and `note` differ only by storage; hypotheses, needs, mechanisms and tensions have no kind, so agents and projects (P160's `audit.py`) invent their own. Alex's requirement (2026-10-01): every kind has one job that overlaps no other and a declared way it links to the rest. The design was stress-tested by three independent designs, a red team, a prior-art review and two dry runs over 52 and 66 real K files (`docs/design/ontology-v2-draft.md`). It must land before the delta migration, or the migration writes into kinds we are about to remove.

## What Changes

- **Layered kind set** (kernel pack, K pack overriding placement): documents (`source`, `call`, `artifact`) → what happened (`signal`) → what we believe (`claim`) → what we do (`option`, `decision`, `question`, `probe`); lists (`register`, `register_item`); capture and log (`capture`, `journal`); containers (`project`, `research`, `person`, `company`).
- **New kinds:** `claim` (a proposition that could be wrong: hypotheses, findings, needs), `option` (something we could build or do), `question` (blocking, request, or tension between claims), `probe` (a test whose outcomes are written before it runs), `capture` (anything that arrived unclassified and must be triaged).
- **BREAKING — removed kinds:** `statement` (facts about a holder become signals or claims `about` it), `scoping_doc` and `note` (fold into `artifact` with `doc_type`), `timeline` (git and change events hold history; dated lines go to `journal`), `stage` (a field on children), `purchase_list` (a register), `dropped_file` (becomes `capture`).
- **Changed kinds:** `signal` (nature, optional value/unit, `about`, evidence); `decision` (made only; based_on, chooses/refuses, consequences, revisit_trigger, executed_by); `source` (may lack a URL when a client handed it over; Takeaways body); `artifact` (root or nested; doc_type, status, superseded_by); `journal` (root or nested); `project` (`horizon: ongoing | bounded`, `part_of`, `stakeholders`); `person` (optional relationship block).
- **Engine:** a kind may be placed at the root or under a parent (two placements); per-kind status enums are enforced; a kind may declare conditional requirements ("refuted needs counter_evidence"); a kernel `sensitivity: normal | private` field on every kind; one supersession spelling (`superseded_by` on the old entity).
- **Jobs:** `match_evidence` proposes evidence for claims instead of statements; `adopt_inbox` writes `capture`; `intro-regen` and `profile-regen` read artifacts and journals instead of notes.
- **BREAKING — vault conversion:** a one-shot conversion rewrites the existing ~1,224 vault entities into v2 kinds (scoping_doc → artifact, statements → signals/claims, timelines dropped, stage folders flattened, purchase lists → registers), as one reviewable commit.
- **Migration rule:** documents migrate whole; a piece becomes its own entity only when another file references it or it carries its own status.

## Capabilities

### New Capabilities
- `claim-kind`: claim fields, statuses, evidence and counter-evidence, contradiction, supersession, expiry.
- `option-kind`: option fields, statuses, links to claims.
- `question-kind`: blocking / request / tension questions and how they are answered.
- `probe-kind`: pre-registered tests of claims.
- `capture-kind`: the triage queue that replaces `dropped_file` and holds K's Inbox notes.
- `entity-sensitivity`: the kernel `sensitivity` field and what `private` changes on read paths.
- `ontology-v2-conversion`: the one-shot conversion of an existing vault to the v2 kinds.

### Modified Capabilities
- `ontology-engine`: root-or-nested placement; enforced status enums; conditional requirements; `statement` no longer a kernel inline kind.
- `bootstrap-ontology`: the shipped kind set and patterns change (no timeline, scoping_doc, note, stage, purchase_list; project horizon; person relationship).
- `evidence-verification`: evidence is proposed for claims, not statements.
- `signal-kind`: new fields; statements removed.
- `ontology-packs`: one strength ladder; subject kinds no longer carry statements.
- `source-kind`: URL optional with a hash key; strength ladder.
- `journal-kind`: a journal may sit at the root.
- `register-kind`: absorbs purchase lists; a register may sit at the root.
- `attachment-inbox`: a dropped file is quarantined as a `capture`.
- `stage-kind`: removed.
- `purchase-list-kind`: removed.

## Impact

- **Packs:** `src/a2kay/bootstrap/packs/kernel/ontology/*.yml` and `packs/k/ontology/*.yml` (new, changed and deleted kind files).
- **Engine:** `core/schema.py` (placement, conditional requirements), `core/field_schema.py`, `services/validation.py` (enum and conditional findings), `services/files/placement.py`, `core/vault_placement.py`, `services/ontology_store.py`.
- **Jobs:** `bootstrap/jobs/match_evidence.py`, `adopt_inbox.py`, `intro_regen.py`, `profile_regen.py`, `services/files/dropped.py`.
- **Tests:** ~71 test files use `note` as a generic test kind and move to `artifact`; dedicated tests for statement, stage, timeline, purchase_list and dropped_file are rewritten or deleted.
- **Vault:** `~/Workspaces/a2kay-vault` is converted in one commit; its `.a2kay/ontology` copy is replaced. The delta migration (`a2kay-lgl`) waits for this change.
- **Not in scope:** the delta-migration tooling (k_source backfill, manifest builder, PDF attachments, sha256 backfill) — tracked separately on `a2kay-lgl`; links-as-values, error-catalogue, mcp-wire-v2.
