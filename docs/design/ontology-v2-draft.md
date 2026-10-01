# Ontology v2 (after red-team, 52-file replay, prior-art review)

## Principle added: decompose only on reference
Documents migrate whole (artifact / source / call). An atomic entity (signal, claim,
decision, question) is minted only when another entity links to it or it has its own
status lifecycle. Facts inside a document stay as cited body text. Replay: fan-out
~6 → ~2 entities per file; removes the #1 hesitation (whole vs decompose, 10/52).
Prior art (Shipman & Marshall 1999): formality the owner will not verify gets gamed.

## Kinds
DOCUMENTS
- source — theirs, keyed by URL. Body gets a "Takeaways" section in our words (sources.md rows).
- call — a recording.
- artifact — ours; root or nested; doc_type (brief, debrief, estimate, wbs, deck, lesson, method, constitution, report...). ABSORBS scoping_doc. Absorbing note: open (Alex 'maybe'), decided by the v2 replay.
OBSERVED
- signal — dated, attributed observation. nature: experience/ask/assertion/announcement/measurement (renamed from `claim`). Optional value + unit (labs, vitals, odometer). No expiry (it happened). about: list[link].
BELIEVED
- claim — proposition that could be wrong; incl. needs ("clients lack X"). Root or nested, about: list[link]. Statuses ≤5: open/supported/contested/refuted/retired; superseded via superseded_by; expired derived from `expires`. evidence/counter_evidence; refuted_by; contradicts → claim (tensions); depends_on.
- statement — DROPPED (Alex 2026-10-02): a dated sourced fact about a company/person is a signal `about` it; an undated judgement about a person is a claim `about` them; holder keeps identity fields only. person gets an optional relationship block (status, trust, influences), sensitivity: private.
ACTED
- option — a solution we could build/do; addresses → claim (the need); optional falsifier/kill criterion; status proposed/chosen/built/refused/parked.
- decision — made only (no `proposed`); based_on, chooses/refuses → option, consequences ("accepting W"), revisit_trigger, superseded_by, executed_by → register_item.
- question — kind: blocking | request (things to ask a client); positions → claim|option; addressed_to; status open/answered/dissolved.
- probe — DEFERRED: pre-registered outcomes live as a claim body section; P126 waves → artifact(report) + claim.
LISTS: register / register_item (tasks, purchases, risks, leads, medications...).
CAPTURE/LOG: capture (status new/parked/triaged/absorbed/dropped; parked = GTD someday, K "incubated"); journal (root or nested, one per date, date_precision for fuzzy dates).
CONTAINERS: project, research, person, company. No `area` kind (Alex 2026-10-01): project gets `horizon: ongoing | bounded` — ongoing has no done status (career, health, home-garden, personal-setup); a bounded project may name its ongoing parent via `part_of` (apartment move inside living there). Project stakeholders: link field [{person, role}].
ENGINE: profile, ask, employment.

## Cross-cutting
- One supersession spelling: superseded_by on the old, every status kind. `## Trail` on every status kind.
- Sensitivity: kernel field `sensitivity: normal | private` — approved by Alex 2026-10-01.
- created_by / recorded_by: agent vs Alex distinguishable.
- Validation phased: migrated legacy data gets a grace flag; new writes strict.
- Re-run the replay on v2 before migration.

## v2 replay (66 K files, 2026-10-01): 29 clear, 35 hesitated, 2 no fit; fan-out median 1, mean 2.1 without status lists
Changes folded in from it:
- "Referenced" means: a typed link, or a legacy id (P003, T7, H002) cited in another file's frontmatter. Referenced pieces get their own entity.
- List rule: a row becomes a register_item only when it has its own status mark ([x], active/answered). A list row becomes a question or claim only when an answer, decision or WBS row links to it. Rows with neither stay as body text.
- probe returns (P160 P003 cited in 12 files; P126 waves): tests → claim, pre-registered outcomes, status open/running/done/abandoned.
- Tension = a question with about: [claim, claim] (kind: tension), settled by a probe or decision. No edge-only tensions (edges cannot be link targets).
- option: supported_by / undermined_by → claim (replaces `addresses`; P126 `kills` → undermined_by); statuses proposed/designed/built/refused/parked.
- source without URL allowed (client-provided docs): keyed by file hash + provided_by.
- note folds into artifact (removes 3 of 4 note/artifact hesitations).
- statement dropped (decided 2026-10-02); current-value lookups (latest ARR) read the latest signal.
