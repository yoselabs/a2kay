## Mapping (measured over P160, 2026-10-03)

| P160 kind | v2 kind | fields |
|---|---|---|
| project (readme) | project | `horizon: ongoing` |
| signal | signal | `date` ← `date_observed`; `nature`: claim→assertion, defect→experience, observation/mechanism/constraint→assertion; `strength`: anecdote/vendor-claim/reasoned→asserted, observed→reported; `status`: stale→live, refuted→withdrawn; `superseded_by` |
| hypothesis | claim | `status`: superseded→retired; `supported_by` S→`evidence`, H→`depends_on`; `contradicted_by` S→`counter_evidence`, H→`contradicts`; `depends_on`, `refuted_by`, `superseded_by` |
| mechanism | option | `status`: partial→built; `addresses`→`supported_by`; `depends_on`; `refused_because`, `revisit_trigger`, `built_in` |
| question | question | `kind: blocking`; `blocks`→`about` |
| decision | decision | `status`: active→accepted; `date` ← `decided`; `from_hypotheses`→`based_on`; `revisit_trigger`; `superseded_by` |
| probe | probe | `tests`; `settles` (single in v2: first kept, the rest in the body) |
| cluster | artifact | `feeds`→`about` |
| `tensions.md ## Tn` | question | `kind: tension`; `CLOSED` in the heading → `answered`, else `open` |

Inverse fields are written on the target: a signal's `feeds` H → that claim's `evidence` (unless the claim already lists it as counter-evidence); a signal's or decision's `supersedes` X → X's `superseded_by`; a hypothesis's `addresses` M → M's `supported_by`; a decision's `settles` Q/T → that question's `answered_by`.

Original values are always kept: the whole source frontmatter under `extra.k_frontmatter`. Values outside these tables keep the kind's default.

## Decisions

- **D1. One module for self-typed corpora, a mapping table per corpus.** P126 is next and has its own types; the walking, reading, linking and inverse-relation machinery is shared, the table is not.
- **D2. Dangling legacy ids are reported, not dropped.** The writer skips a relation whose target is missing silently; prep lists them first (P160: ~100).
- **D3. Slugs are vault-unique** (slug-named kinds: signal, artifact), led by the legacy id (`s001-…`) so they stay recognisable.
- **D4. A link a kind condition needs is recovered from the body, never invented.** 29 superseded signals, 9 answered questions and the closed tensions carry their successor or answer only in prose (`superseded by [[S441]]`, `answered by [[D028]]`, `Closed by [[P005]]`): the first id of an allowed kind on the line holding the word becomes the link. A done probe's `result:` text becomes a signal (date: the first date in it, else `opened`) that its `result` field links. A probe's `**Pre-registered outcomes.**` lead-in becomes the `## Outcomes` section its condition requires.
