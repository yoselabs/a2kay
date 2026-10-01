## Context

The kinds grew one migration at a time: `signal`, `scoping_doc`, `artifact`, `note`, `statement`, `timeline`, `stage`, `purchase_list`, `dropped_file`. Each was reasonable alone; together they overlap. Evidence, measured 2026-10-01:

- Vault counts: scoping_doc 215, decision 154, artifact 105, register_item 82, source 63, signal 11. Agents do not pick `signal`; they put everything into `scoping_doc`.
- 231 of 235 timelines hold the same empty skeleton (`a2kay-wsj`).
- `stage` has 0 instances in the vault.
- K holds four home-made versions of "claim + evidence + status" (K hypothesis registers, P160 hypotheses, P126 findings, R167 `claims.yaml`) and three of "dated quote from a source" (P160 signals, P126 evidence rows, fetched-source notes). None has a kind.

Recorded as ADR 0043 (`docs/adr/0043-ontology-v2-one-job-per-kind.md`). The design was reached in `docs/design/ontology-v2-draft.md`: three independent designs (epistemics, minimal kind count, the agent at write time), a red team, a prior-art review (Tana, Capacities, PARA, GTD, IBIS, PROV-O, MADR, opportunity-solution trees, Shipman & Marshall 1999), and two dry runs over 52 and 66 real K files.

Engine facts (impact inventory, 2026-10-01):
- Almost no code names a kind. The exceptions are `match_evidence` (statement), `adopt_inbox` and `files/dropped.py` (dropped_file), `intro_regen` and `profile_regen` (`kinds: ["note"]`), `extract_shared_sources` (source), and the companion emission in `core/schema.py:254` that creates timelines through cardinality `"1"`.
- A kind has one `file_pattern`; `{parent_path}` makes a parent required (`placement.py:93`).
- Typed links with unions exist (`link[a|b]`); `link_target` blocks.
- Enums exist but a value outside one is a `type_coerce` **warn** (`validation.py:86`).
- There is no conditional requirement for kind fields; the meta-schema's `if` is used only for `storage: inline`.
- The inline-kind machinery stays: `employment` uses it.

## Goals / Non-Goals

**Goals:**
- Each kind has one job, a "pick this when" rule that excludes its neighbours, and declared links.
- P160, P126 and research content land with nothing ad hoc left (`audit.py` rules become validation).
- The existing vault converts in one reviewable commit.
- An agent at write time picks a kind without hesitating between two.

**Non-Goals:**
- The delta-migration tooling (`a2kay-lgl`).
- Links as values, the error catalogue, mcp-wire-v2.
- Views (P160 `_index.md`, dashboards): queries, not kinds.
- A task tracker beyond `register` with `item_kind: task`.

## Decisions

### D1. Four layers, one job per kind

```
 documents      source (theirs) · call (a recording) · artifact (ours)
   ▲ evidence
 happened       signal       dated, attributed observation; can go stale, cannot be wrong about having happened
   ▲ evidence / counter_evidence
 believed       claim        a proposition that could be wrong
   ▲ supported_by / based_on / tests
 acted          option (could do) · decision (chose) · question (unknown) · probe (test)
 ───────────────────────────────────────────────────────────
 lists          register → register_item       (task, purchase, risk, lead, medication…)
 capture/log    capture (must leave) · journal (one per date)
 containers     project (horizon) · research · person · company
 engine         profile · ask · employment (inline)
```

Pick rules, in order, first match wins:

| kind | pick when |
|---|---|
| artifact | a document we wrote, read whole (brief, debrief, estimate, wbs, deck, lesson, method, report, memo, constitution) |
| source | a document someone else wrote that we read |
| call | a recording or transcript of a conversation |
| signal | something happened, was said or was measured on a date |
| claim | a proposition that could be wrong — a hypothesis, a finding, a need ("clients lack X") |
| option | something we could build or do |
| decision | a choice that was made |
| question | an unknown: blocking work, a request to someone, or a tension between two claims |
| probe | a test of a claim whose outcomes were written before it ran |
| register_item | a row in a homogeneous list with its own status |
| capture | arrived unclassified; must be triaged |
| journal | the running narrative of one day |

Alternative rejected: the 12-kind minimal set (hypothesis, decision, signal, mechanism, question, probe all as `register_item` with `item_kind`). It removes kinds but types every link as `link[register_item]`, so `link_target` cannot refuse a decision where a claim belongs — and P160's graph lives on those links.

### D2. Decompose only on reference

Documents migrate and are written whole. A piece inside a document becomes its own entity only when (a) another entity links to it, or a legacy id it carries (P003, T7, H002) is cited in another file's frontmatter, or (b) it carries its own status mark (`[x]`, active/answered). Otherwise it stays as text in the body. Dry run: median entities per K file 2 → 1; mean 6 → 2.1 excluding status lists.

Why: Shipman & Marshall — structure the owner will not verify gets gamed; agents pick the kind that passes validation, not the one that is right.

### D3. `statement` is removed; facts are signals or claims `about` their holder

A dated, attributed fact about a company is a `signal` with `about: [[company/…]]`. An undated judgement about a person ("blocks the deal") is a `claim` about them. A holder keeps identity fields only (website, country, employment). Current values ("latest ARR") are read from the latest signal.

Alternative rejected: keep `statement` with a tie-break rule ("no date and no source → statement"). The dry runs hesitated on it 8 times in 52 files; the rule moved the hesitation, it did not remove it.

### D4. Claim

Fields: `title`*, `status` (open | supported | contested | refuted | retired), `evidence` and `counter_evidence` (`list[link[signal|source|call|artifact]]`), `refuted_by` (same target), `depends_on` (`list[link[claim]]`), `contradicts` (`list[link[claim]]`), `about` (`list[link[any]]`), `expires` (date), `superseded_by` (`link[claim]`). Body guidance: Claim / Reasoning / Falsifier / Cheapest test / If true then / Trail. Placement: root (`Claims/`) or under a container.

- A hypothesis is an open claim that names a falsifier; a finding is a supported claim, usually with `expires`.
- No `confidence` field: it is read from status plus the strength of the evidence (runbook rule "confidence is prose tone" holds).
- `expired` is computed from `expires` at read time, not stored.

### D5. Option, decision, question, probe

- **option:** `status` (proposed | designed | built | refused | parked), `supported_by` / `undermined_by` (`list[link[claim]]`; P126 `kills` → `undermined_by`), `depends_on`, `refused_because`, `revisit_trigger`, `built_in`. A need is a claim, a solution is an option (opportunity-solution trees keep the two apart).
- **decision:** exists only when made — no `proposed` status (a candidate is an option). `status` (accepted | superseded | reversed), `based_on` (`list[link[claim]]`), `chooses` / `refuses` (`list[link[option]]`), `consequences` (the "accepting W" of the Y-statement), `revisit_trigger`, `executed_by` (`list[link[register_item]]`), `superseded_by`.
- **question:** `kind` (blocking | request | tension), `about` (`list[link[any]]`; for a tension, the two claims), `positions` (`list[link[claim|option]]`), `addressed_to` (`link[person|company]`), `answered_by` (`link[decision|probe|signal]`), `status` (open | answered | dissolved). Distinct from `ask`, which is a system-to-owner prompt deleted when answered.
- **probe:** `tests` (`list[link[claim]]`), `settles` (`link[question]`), `result` (`list[link[signal]]`), `status` (open | running | done | abandoned); body must hold `## Outcomes` written before `running`.

### D6. Documents

- **artifact** absorbs `scoping_doc` and `note`. `doc_type` (string, guidance lists the K subtypes), `status` (draft | working | delivered | superseded), `superseded_by`. Root (`Docs/`) or nested. Attachments and projection unchanged.
- **source** keeps `Sources/{id}-{slug}`. `url` optional; when absent, a source is identified by the sha256 of its attachment plus `provided_by` (a client-provided document). `strength` on the one ladder (D9). Body guidance adds a Takeaways section in our words (K `sources.md` rows).
- **call** unchanged.

### D7. Signal

`date`*, `nature` (experience | ask | assertion | announcement | measurement — `claim` renamed to keep the word for one kind), optional `value` + `unit` (labs, vitals, odometer, ARR), `evidence` (`list[link[source|call|artifact]]`), `attributed_to` (`link[person|company]`), `about` (`list[link[any]]`), `status` (live | superseded | withdrawn), `superseded_by`. No expiry: it happened. Placement under a container.

### D8. Lists, capture, journal, containers

- **register / register_item:** a register may sit at the root (`Registers/`); `purchase_list` becomes a register with `item_kind: purchase`. Status vocabulary stays per register (not enforced, as today).
- **capture:** replaces `dropped_file` and takes K's Inbox notes. `status` (new | parked | triaged | absorbed | dropped), `subtype`, `absorbed_into` (`link[any]`), attachments with `sha256` (dedupe, as `dropped_file` today). Root `Inbox/`.
- **journal:** root (`Journals/{yyyy}/{mm}/{date}`) or nested; one per date per place; `date_precision` (day | month) for fuzzy K dates.
- **project:** `horizon` (ongoing | bounded) — an ongoing project has no done status; `part_of` (`link[project]`); `stakeholders` (`list[object]` of person + role). No `area` kind (Alex, 2026-10-01).
- **person:** optional `relationship` object (status, trust, influences).
- **timeline** and **stage** are removed. Hand-written dated lines go to `journal`; a stage becomes a `stage` string field on children plus a `stages` list on the project.

### D9. Cross-cutting

- **Placement:** a kind may declare a root pattern and a nested pattern; a create with a parent uses the nested one.
- **Status enums are enforced** (`invalid_status` for `status`, `invalid_value` for any other enum field; blocking). No grace mark: the conversion maps every stored value through a per-kind table, and a value it cannot map blocks the apply until a mapping is added (one rule, not a second validation mode).
- **Conditional requirements:** a kind declares `conditions:` — `when` a field has a value, `require` fields, `require_one_of` fields, `require_section` (a body heading), or `disallow` values (refuted → `refuted_by` or `counter_evidence`; refused → `revisit_trigger`; a probe running → `## Outcomes`; an ongoing project → not `done`). Checked in Python beside the field schema, reported as `required_field`, `missing_section` or `invalid_status`; JSON Schema `if`/`then` was rejected because its errors cannot name the condition that fired.
- **Supersession:** one spelling, `superseded_by` on the old entity, on every status-bearing kind. Status-bearing kinds carry a `## Trail` body section.
- **One strength ladder** on evidence-capable kinds (source, call, artifact, signal): felt < asserted < reported < documented < measured.
- **Sensitivity:** postponed (Alex, 2026-10-02) to its own change; what `private` hides is undecided.

## Risks / Trade-offs

- [Five new kinds add guidance tokens to every session (~1–1.5K)] → guidance kept to the pick rule plus fields; measure with `a2kay-p9q`.
- [Conversion rewrites ~1,224 vault files] → one commit, dry-run report first, `make check`-style doctor run on the result; git keeps the old state.
- [Legacy data fails new enum and conditional rules] → the conversion maps or reports every such value before it writes; nothing is left for validation to tolerate.
- [~71 test files use `note` as a generic kind] → mechanical move to `artifact` at the root.
- [Agents still misfile] → log kind chosen vs kind corrected for the first 200 creates after migration.

## Migration Plan

1. Engine features (D9) behind the existing kinds; tests first.
2. New and changed kind files in the packs; removed kinds deleted; jobs moved.
3. Conversion job (`ontology-v2-conversion`): dry run on the vault, report counts per mapping, Alex reviews, write as one commit.
4. Replace the vault's `.a2kay/ontology` copy.
5. Delta migration (`a2kay-lgl`) then writes into v2 kinds.

Rollback: revert the conversion commit in the vault and the change in the repo.

## Open Questions

- Root folder names: `Docs/`, `Claims/`, `Registers/`, `Inbox/`, `Journals/` — proposed, not confirmed.
- Strength ladder words: the count is fixed (5); the words are negotiable.
