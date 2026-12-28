---
id: 0053
title: Kernel kinds renamed to plain words a cold agent reads right
statement: Kernel kinds use plain names; the explicit constitution view carries the notebook brief; vault format 2 converts legacy kinds.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0053 — Kernel kinds renamed to plain words a cold agent reads right

## Context

ADR 0043 gave the kernel one job per kind. Its names were a hybrid of argumentation, Lean-startup and build
vocabulary, and three of them carried the wrong everyday sense. The naming study
(`reports/grill/naming.md`, 2026-10-17) gave fresh agents only a list of kind names and twelve utterances to file:
the current names scored 9/12 with or without a brief, and both failures were the ones seen in production
(`signal` read as "a hint", so plain facts went to `claim`; `claim` read as "what the speaker claimed"). A
plain-English set scored 12/12 in every run. Field names read the same under either set.

## Decision

1. **The renames** (owner, 2026-10-17), everywhere at once with no alias or fallback reader (ADR 0049):

   | was | is | folders |
   |---|---|---|
   | `signal` | `observation` | `{parent}/signals/` -> `{parent}/observations/` |
   | `claim` | `assessment` | `Claims/` -> `Assessments/`, `{parent}/claims/` -> `{parent}/assessments/` |
   | `probe` | `experiment` | `{parent}/probes/` -> `{parent}/experiments/` |
   | `artifact` | `doc` | `Docs/` kept, `{parent}/artifacts/` -> `{parent}/docs/` |
   | `capture` | `inbox` | `Inbox/` kept |
   | `company` | `org` | `Companies/` -> `Orgs/` |

   `source`, `call`, `option`, `decision`, `question`, `list`, `list_item`, `journal`, `project`, `person`,
   `research` and `ask` keep their names. Field names do not move: a `link[...]` target follows its kind
   (`set[link[observation|source|call|doc]]`), and a field whose name embeds an old word keeps it (`call.companies`).
2. **The brief.** The kernel's seeded constitution opens its `global` rules with one sentence, which `intro(view="constitution")` carries:
   "This is an analyst's notebook: observations are logged as they happen, assessments are what we judge from them, and
   options, decisions, questions and experiments are what we do about it. Documents are ours (`doc`), theirs (`source`),
   a conversation (`call`) or not yet sorted (`inbox`)." HTML comments in the owner's seed files are notes to their author
   and are no longer sent to an agent, which pays for the sentence in the explicit constitution view.
3. **Vault format 2** (ADR 0051). `a2kay migrate` converts a vault in one idempotent step
   (`a2kay_migrations/ontology/kernel_kinds.py`): kind files (an unedited copy is replaced by the shipped one), the folders above,
   each note's `type`, every link anchor and `kay://` URI, bare refs in frontmatter, the retired-ids ledger, the
   validation baseline and the config. Labels and aliases are left as written.

## Consequences

- An older a2kay refuses a converted vault and this a2kay refuses an unconverted one, until `a2kay migrate`.
- ADRs before this one keep the old names: they are the record of what was decided then.
- A bundled job copy in a vault still names the old kinds until `a2kay migrate --refresh-jobs`.

## History

- 2026-11-08: ADR 0068 moves the notebook brief to the explicit constitution view; the overview is a bounded plugin directory.

- 2026-10-17: accepted (owner yes on the naming study, a2kay-6x01.17); the renames amend the kind names of ADR 0043.
