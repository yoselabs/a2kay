<!--
  EXPLORATION ARTIFACT (opsx:explore) — SUPERSEDED, archived 2026-07-22.

  This change was never implemented as itself. Its "proper sequence" (design.md
  §Proper sequence) was delivered by five separate changes, each shaped and shipped
  on its own:

    step 1  nested object validation   -> `object` / `list[object]` tokens in
                                          core/field_schema.py
    step 2  the statement primitive    -> 2026-07-07-statement-primitive
    step 3  reify in the graph         -> 2026-07-08-reify-statements
    step 4  evidence-strength + basis  -> 2026-07-08-evidence-strength-and-basis
                                          (+ 2026-07-08-strength-field-enum);
                                          this also resolved open question Q3
    step 6  ingestion constitution     -> 2026-07-08-ingestion-constitution

  Only **step 5, reactive verification**, remains unbuilt. It continues as its own
  change rather than inside this artifact; open questions Q4 and Q6 below are its
  inheritance, and Q5 was answered by the ingestion-constitution change.

  NOTE for anyone reading the header this replaced: it claimed the A-vs-B storage
  fork was open and blocked all work. That was stale — §Open Questions has recorded
  it RESOLVED (D7/D8/D9) since 2026-07-08. The header outlived the decision.
-->

## Why

The K→a2kay companies pilot hit `acme`/`contoso-capital`, which carry a structured `claims:` frontmatter list — assertions about the company, each with a linked entity, a date, and a confidence. This is real, sourced knowledge, not machinery. Two things became clear: (1) a2kay has no primitive for "a structured, sourced finding stated on an entity that interconnects to another entity" — and body prose can't hold it (you can't reliably parse narrative back into typed edges); (2) a flat `confidence` value is the wrong epistemics — it can't tell "I'm sure but have no proof" from "a document proves it." Until a2kay can ingest structured statements *with honest provenance*, every ingestion either loses structure or lies about certainty. This blocks the migration and, more importantly, governs how **all** knowledge enters a2kay.

## What Changes

- **A statement primitive** — a lean unit that states a finding on a subject entity, optionally interconnects to an object entity, and links supporting evidence. Naming (claim / signal / statement) and storage form (nested validated field vs reified entity) are the open forks (design §Open Questions).
- **Basis, not confidence** — replace the flat, author-declared `confidence` with a `basis` that is **derived** from the strongest linked evidence (`asserted` < `corroborated` < `documented`). Strength lives on the evidence entities, not the statement. Best-evidence-wins.
- **Evidence-driven, reactive verification** — no per-statement `verify_by` field (often unknowable, and choosing the right proof can itself be research). Instead, ingesting a document triggers "what open statements does this support?", attaches it as evidence, and upgrades `basis`.
- **The ingestion constitution** — a living, accruing ruleset ("elevate this body paragraph to a statement", "kind→type", "an uploaded doc re-verifies open statements") that binds **all** future entities, likely rooted in `intro`. Each ingested entity may teach a rule; rules land in a2kay or a backlog, then apply uniformly.
- **BREAKING** (possible, fork-dependent): if the primitive is a nested validated field, the field-schema engine gains an object/record type token (today it is flat-only: `string`/`int`/`bool`/`datetime`/`list[string]`).

## Capabilities

### New Capabilities
- `knowledge-statements`: the statement primitive — shape, subject/object/evidence links, and `basis` derivation.
- `evidence-verification`: reactive verification — ingesting evidence re-evaluates open statements and upgrades basis.
- `ingestion-constitution`: the accruing, globally-applied ingestion ruleset rooted in `intro`.

### Modified Capabilities
<!-- Fork-dependent; NOT locked in this exploration:
     - ontology-engine / field-schema: only if the primitive is a nested validated field (adds an object/record type token).
     - graph-index: the indexer turns statement subject/object/evidence links into edges.
     - discovery-handshake (intro): hosts the ingestion constitution.
     Left unlisted until the design forks resolve. -->

## Impact

- **Concept model:** introduces statements + evidence + basis as first-class, feeding the deferred [graph-as-query-surface] and the self-improving-loop threads.
- **Code (fork-dependent):** `core/field_schema.py` (object token, only if A wins); `services/graph_indexer.py` + `graph_store.py` (statement links → edges); `bootstrap` ontology (a `statement`/`signal` kind, only if B wins); `intro`/`prompt.md` (constitution).
- **Grounding that already exists:** `raw_signal` (converted-attachment) is the evidence side; `attachment-projection` turns uploaded docs into markdown entities; `intro` (ADR 0015) is the connect-time charter. The new work links these, it does not invent the evidence pipeline.
- **Out of scope:** the companies migration run (resumes under this once the primitive lands); a full verification-strategy library (future); the generic graph-property-query capability (separate deferred thread).
