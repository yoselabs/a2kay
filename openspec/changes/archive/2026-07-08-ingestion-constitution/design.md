## Context

Step 6 (final) of the structured-knowledge-ingestion sequence. The prior five steps built
the *mechanics* of typed knowledge (nested-field-validation → statement-primitive →
reify-statements → evidence-strength-and-basis → reactive-verification). This step builds
the *discipline* around them: the accruing ruleset that challenges every ingest for
structure and applies to all future entities (design D6).

Two facts from the codebase reshape the naive framing:

1. **`when_to_use` already surfaces at both connect-time and write-time.** `intro`'s
   `ontology` section and `ontology.describe(type)` both carry it. A per-type advisory
   channel already fires at the moment of ingest — the constitution extends it, it does
   not invent it.
2. **Anything mechanically checkable is already validation.** The blocking layer
   (`validation-service`: required fields, enums, type coercion) sits *below* the
   constitution. So a constitution rule can only ever be *surfaced*, never *enforced* —
   it is the judgment layer, and judgment is not blockable.

```
  HOW a2kay tells an agent to structure knowledge — three layers, by enforceability

  1. VALIDATION         BLOCKING · mechanical    required content, strength enum   EXISTS
  2. ONTOLOGY GUIDANCE  ADVISORY · per-type      when_to_use, field descriptions   EXISTS
  3. CONSTITUTION       ADVISORY · cross-cutting  "confidence never → basis"        THE GAP
```

## Goals / Non-Goals

**Goals:**
- A single living home for cross-cutting ingestion judgment rules that bind all entities.
- Deliver the relevant rule slice at the moment of ingest, reusing the advisory channels
  that already fire there (`intro`, `describe`).
- Seed it with the companies pilot's two frozen, real-data-validated rules.
- Keep it prose — human-authored, human-gated, inspectable, git-versioned — so it can't
  rot into tribal knowledge (the [constitution drift] risk).

**Non-Goals:**
- Automatic accrual (friction → proposed rule). That is a later marriage with
  `add-feedback-loop` (the capture edge). This change lands the artifact + surfacing +
  seed only.
- A rule schema / structured registry / query API. Markdown headings are the only
  structure.
- Enforcement / blocking. The constitution never rejects a write (validation does that).
- Per-type routing guidance. That stays in ontology `when_to_use`; the constitution owns
  only what spans types.

## Decisions

**D-A. Storage: a prose file at `.a2kay/constitution.md`, headings are scope keys.**
Mirrors the existing indexer-skipped vault artifacts (`context.distilled.md`,
`.a2kay/feedback/`): git-committed, diffable, agent-readable, NOT an ontology entity (no
graph/search/stats pollution). Each `##` section is keyed by a **scope**: a field name
(`statements`, `strength`) or the literal `global`. Body under a heading is free prose
(one or more rules). This is "just enough structure" — heading-matching enables scoped
delivery (D-B) without a rule schema. Rejected: a structured YAML registry (buys curation
an agent can't execute — it still just reads prose) and pure unstructured prose (no way to
scope the write-time slice).

**D-B. Surfacing: both connect-time (`intro`) and write-time (`describe`), scoped.**
- `intro` `constitution` section → the `global` section body + the list of non-global
  scope headings (the spine: "there is a constitution; here are its domains").
- `ontology.describe(type)` `constitution` field → the `global` section body + every
  section whose heading matches a field the type **declares**. So `describe("company")`
  (company has a `statements` field) returns the `## statements` rules; a type without
  `statements` does not. This is the load-bearing decision: the rule reaches the agent
  *at the ingest it governs*, not only at cold connect. Rejected: `intro`-only (connect
  is often many turns before the write — recall/drift risk).

**D-C. Accrual: human-gated prose now; auto-triage deferred to the feedback loop.**
The constitution is edited like the profile kernel (`entity.update`-style human edit of a
load-bearing file), never auto-mutated. `add-feedback-loop` captures friction ("this
structural decision had no rule") as `.a2kay/feedback/` markdown; a later change triages
those into constitution rules. The two are the ends of one loop — this change builds the
*curated output* end and its surfacing; the *capture* end already has a parked proposal.

**D-D. Scope this change: seed + surface only.** Land `.a2kay/constitution.md` with the
pilot's two rules under `## statements` and an empty `## global`, wire the two surfaces,
ship the seed in the bootstrap packs. No auto-triage, no new verb, no surface-count change.

**D-E. Read path: a small parser, not a store.** A `constitution` read service parses the
markdown into `{scope_heading: body}` (plus `global`). It is read-only and stateless —
re-read per call like the other discovery prose sources; the file is small and edits are
rare. `describe` needs the ontology schema (for the type's declared field names) already
in hand, so scope-matching is a set-intersection in the router, no new dependency.

**Seed content (`.a2kay/constitution.md`):**
```markdown
## global

<!-- Cross-cutting ingestion rules that bind every entity. Seeded empty. -->

## statements

- **Confidence never becomes basis.** A source's stated confidence (high/medium/low) is
  say-so, not proof. `basis` derives only from resolved `evidence` (asserted <
  corroborated < documented). Fold a confidence signal into the `content` prose as tone
  (plain / "reportedly" / "possibly") — never into a field, never into basis.
- **A temporal qualifier folds into `content` until a field exists.** The statement
  primitive has no `since`/`until`. Write the date as natural prose in the same sentence
  ("...since April 2017"). If structured temporal querying is later wanted, that is an
  ontology change (backlog), not a reason to drop the date.
```

## Risks / Trade-offs

- **[constitution drift]** — an accruing prose ruleset can rot. Mitigated: it is a single
  git-versioned file, inspectable in every diff, surfaced in `intro` so staleness is
  visible. Not mitigated by structure (deliberately — see D-A).
- **[heading-scope collision]** — a scope heading that is *not* a real field name (typo,
  or a concept that isn't a field) silently never surfaces via `describe`. Accepted:
  `global` always surfaces; a mis-scoped rule still shows in `intro`'s spine + the file
  diff. A future lint could warn on non-`global` headings that match no declared field.
- **[recall at ingest]** — even with `describe` delivery, an agent may not call `describe`
  before every write. Accepted: this is advisory guidance, not a gate; `describe` is the
  documented pre-write step, and `intro` is the connect-time backstop.
- **[seed vs live divergence]** — bootstrap ships a seed; a live vault's file may drift
  from it. Correct and intended (it's meant to accrue). Bootstrap only writes the seed
  when the file is absent (never overwrites a live constitution).
