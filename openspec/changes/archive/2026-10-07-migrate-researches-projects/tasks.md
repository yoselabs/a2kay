Tests-first (AGENTS.md §2). Scope set by the survey in `design.md`, which measured the
original proposal's premise and found it did not hold.

**Decision (2026-07-22): option A — extract only the citations more than one owner
cites.** 651 of 687 URL-carrying citations are single-owner; promoting them all would
create ~687 entities to de-duplicate ~36, which the kernel constitution's `strength`
scope explicitly forbids.

## 1. Survey (read-only)

- [x] 1.1 Measure the real vault before implementing anything. Findings in `design.md`:
      88% of the 2371 files are already not entities, the dedup payoff is 5%, and 405
      typed files use ~120 vocabularies against an 18-kind ontology.
- [x] 1.2 Record the three sized options and take the decision to the vault owner.

## 2. The parser

- [x] 2.1 Test: the real hand-written bibliography shape parses (`###` blocks, `##`
      section regrouping, `- **Key:** value` fields, cross-reference parentheticals).
- [x] 2.2 Test: a citation missing fields is kept, not dropped — three years of
      hand-authoring means tolerance is the requirement.
- [x] 2.3 Test: cosmetic URL differences fold together; a query string does not (it is
      often identity, e.g. an arXiv `?v=`).
- [x] 2.4 Write `services/bibliography.py` — pure, read-only, no entity creation.

## 3. The extraction filter

- [x] 3.1 Test: a single-owner citation is never extracted (the survey's whole finding).
- [x] 3.2 Test: two bibliographies in one folder count as one owner — splitting
      citations across `sources.md` and `references.md` corroborates nothing.
- [x] 3.3 Test: the id is content-addressed on the URL, so a third citer does not re-key
      an already-created entity and re-runs are idempotent.
- [x] 3.4 Write `shared_citations` + `to_frontmatter` (leaving `strength` unset so the
      kind's `corroborated` default applies — a citation is not a primary record).

## 4. The job

- [x] 4.1 Test: dry-run is the **default** and writes nothing, while still reporting
      exactly what it would create.
- [x] 4.2 Test: `apply=True` creates the entity at the k pack's `Sources/{id}-{slug}.md`.
- [x] 4.3 Test: the bibliographies themselves are never edited.
- [x] 4.4 Test: re-running does not duplicate, and one failing citation does not abort.
- [x] 4.5 Write `bootstrap/jobs/extract_shared_sources.py` — no schedule, no triggers;
      a migration is run deliberately via `admin.run_job`, not swept.

## 5. Verify against reality

- [x] 5.1 Run the parser read-only against the live vault. **1070 citations parsed, 671
      with a usable URL, 28 shared.**
- [x] 5.2 Fix what the real data exposed: three real bibliographies carry an unfilled
      `### Source Title` / `**URL:** https://...` template stub, which parsed naively
      became the single most-cited "citation" in the vault. Rejected structurally
      (`is_usable_url`), not by blocklist. This is why 5.1 runs before shipping.
- [x] 5.3 `make check` green, no carve-outs.

## 6. The write pass — not needed (2026-10-07)

The migration folded all but one bibliography into research bodies; 63 `source` entities
exist. Run read-only on 2026-10-07, `shared_citations` over the vault found 28 citations in
one file and 0 shared, so there is nothing to extract.

- [x] 6.1 (not needed) Run `admin.run_job(name="extract-shared-sources")` and read the 28 proposals.
- [x] 6.2 (not needed) Re-run with `{"apply": true}` to create them. **The agent cannot do this: the
      real vault is read-only to it, and this is a write to a personal knowledge base.**
- [x] 6.3 (not needed) Decide whether the bibliographies should then *link* to the new entities.
      Deliberately not built — rewriting 61 hand-written files is a separate decision
      nobody has made, and the extraction is useful without it.

## Out of scope, deliberately

- **Ontology reconciliation** (survey Finding 2): the ~120 ad-hoc `type:` vocabularies
  vs the 18 shipped kinds. The biggest question the survey turned up and the least
  urgent, because untyped files are simply not indexed and cost nothing. Needs its own
  change.
- **Typing the ~2100 unindexed narrative files** (Finding 1). They are correctly not
  entities; migrating them would manufacture nodes nobody asked for.
