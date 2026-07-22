# Design — migrating Researches/ and Projects/

## Status: the proposal's premise does not survive the survey

This change was filed as a stub in 2026-07-08 so the intent would not be lost, with
scope explicitly deferred: "batching and a read-first/verify strategy to be shaped when
this change is picked up." Picking it up starts with a read-only survey of the live K
vault, and the survey contradicts both of the proposal's stated payoffs.

**No implementation should start until the decision at the end of this document is
made.** What follows is measurement, not opinion.

## What is actually there (measured 2026-07-22, read-only)

```
Researches/          143 folders    1052 .md
Projects/             99 folders    1319 .md
Sources/                0 folders      0 .md      ← does not exist yet
                                    -------
                                     2371 .md total
```

### Finding 1 — 88% of these files are not entities, and never were

The k pack's patterns are `Researches/{id}-{slug}/readme.md` and
`Projects/{id}-{slug}/README.md`. The indexer walks every `.md`, calls
`_identify_type`, and **silently skips any file matching no `file_pattern`**
(`graph_indexer.py:239-241`). So of 2371 files, roughly **242 are indexed today** — one
readme per folder — and the other ~2100 (`sources.md`, `adoption-package/07-cost.md`,
session debriefs, deck outlines, spikes) have always been invisible to the graph.

That is not a defect to be migrated away. Those files are prose in git, findable by
search, and correctly not entities. **The largest part of the proposed migration is
work that does not need doing**, and doing it would convert 2000 narrative documents
into graph nodes nobody asked for.

### Finding 2 — the typed files use a vocabulary the ontology does not have

Only **405 of 2371** files declare a `type:` at all, and they use **~120 distinct type
strings** accreted from the discovery-workspace skill and older conventions:

> `hypothesis`, `session-debrief`, `lab-register`, `scope-area`, `playbook`, `brief`,
> `feature-map`, `risk-register`, `wbs-estimate`, `pricing-hypothesis`, `prfaq`,
> `raw-transcript`, `ingest-watermark`, `value-thesis`, `positioning-note`, …

The shipped ontology has **18** kinds. The overlap is `project`, `research`, `journal`,
`register`, `signal`, `timeline` — six, and even those do not always mean the same
thing. So "migrate onto the shipped ontology" is not a mapping exercise; it is a
proposal to collapse ~120 organically-grown vocabularies into 18, across a knowledge
base whose owner uses those vocabularies daily. That is an ontology decision, not a
data migration, and it is not this change.

### Finding 3 — the dedup payoff is 5%

The proposal's specific promise was bibliographies becoming "top-level `source` entities
reused/evidence-linked across many owners rather than duplicated per research." The
bibliographies are real and well-structured — 61 files, 1070 `###` citation blocks, 687
carrying a `- **URL:**` field in a regular `URL / Date reviewed / Type / Published /
Relevance / Key takeaways` shape, so extraction would be mechanical.

But: **651 of those 687 URLs are distinct.** Only ~36 citations are shared by more than
one research, and the most-shared is cited 3 times. **94.8% of citations belong to
exactly one owner.** Extracting them all would create ~687 top-level entities to
de-duplicate 36. The reuse premise is essentially absent.

### Finding 4 — the constitution rule shipped this week argues against doing it

`source-vs-artifact-authoring-rule` (archived 2026-07-22) put this in the kernel seed,
under the scope that governs exactly these writes:

> **Not every citation deserves an entity.** Ask: does this need to be found again as a
> discrete thing? Yes → its own entity. No, but it supports a claim → fold it into one
> synthesis entity alongside its siblings. Neither → do not evidence it at all. A
> bibliography of forty one-line citations that nothing will ever look up again is
> forty entities of noise.

A bulk extraction of 687 citations is the precise thing that rule tells an author not to
do. Shipping both would mean the vault's own guidance contradicts the vault's largest
migration. Whichever way this goes, one of the two has to yield, deliberately.

## What is left that is genuinely worth doing

Stripping out what the survey eliminated, three candidates remain, smallest first:

**A — Extract only the shared citations.** The ~36 URLs cited by more than one research
become `Sources/` entities; everything else stays as prose in its bibliography. Delivers
the entire dedup win, creates ~36 entities instead of 687, and is consistent with the
constitution rule. Makes `Sources/` exist and gives the evidence matcher real targets.

**B — Extract on demand, no bulk pass at all.** A citation becomes a `source` entity at
the moment someone evidence-links a statement to it. Zero migration; the constitution
rule is the whole policy. Costs nothing and defers everything.

**C — Bulk-extract all 687, and amend the constitution rule.** Only justified if the
goal is not dedup but making the whole bibliography evidence-linkable — every citation
citable, `basis` derivable everywhere, the matcher's search pass richly stocked. This is
a defensible goal, but it is a *different* goal from the one in the proposal, and it
requires consciously overriding the rule in Finding 4.

## Decision required

Which of A / B / C — or a fourth thing the survey suggests to its owner. This is a
2000-file operation on a personal knowledge base under an agent-read-only constraint;
the agent should not pick.

Whatever is chosen, two constraints hold:

- **Dry-run first.** Any extractor ships with a mode that writes nothing and emits the
  proposed entities for review. The real vault is read-only to the agent, so the human
  runs the write pass regardless.
- **Ontology reconciliation (Finding 2) is out of scope** and needs its own change. It
  is the biggest question the survey turned up and the least urgent, because today's
  untyped files cost nothing.
