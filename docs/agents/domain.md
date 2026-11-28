# Domain language and decisions

This repo is **single-context**: one set of domain docs at the root, no per-package contexts.

| what | where | rule |
|---|---|---|
| Glossary | `CONTEXT.md` at the repo root | One canonical name per concept; each entry has a definition and, where a stray name exists, `_Avoid_:` names. Use these names in code, tests, beads and commits |
| Decisions | `docs/adr/NNNN-slug.md` | One file per decision topic, numbered, never renumbered (0001–0025 live in the owner's project vault, outside this repo). Living: rewritten when the decision changes |
| Decision index | `docs/adr/INDEX.md` | Generated from ADR frontmatter, one line per decision in force; never hand-edit. It is all you need to work: open an ADR only to challenge or change it |
| Behavior | `backend/tests/usecases/**/*.feature` and the unit tests | What the system does, as scenarios that run. A change's spec lives in its epic bead (ADR 0048) until the epic closes |
| Design docs | `docs/design/` | Longer-form design records (`docs/design/philosophy.md`, `docs/design/node-model-architecture.md`, `docs/design/primitive-shelf.md`, …) |

## CONTEXT.md

- Add a term the moment a concept needs a name; rename in code when a term changes.
- A term in two senses is two terms. Resolve it, do not footnote it.
- General engineering words keep their ordinary meaning; define only what is yours.
- A concept you need that is not there is a signal: either you are inventing language the project
  does not use (reconsider) or there is a real gap (add the term).

## ADRs

- Frontmatter: `id`, `title`, `statement` (one line, the decision as it stands), `concerns`, `status`
  (proposed/accepted/superseded/rejected), `decided_by`, `updated`.
- Body, short: the decision and why on top; rejected options, one line each with the reason;
  `## History` below: dated entries, each with what changed, the trigger, and why the dropped choice was dropped.
- Changing a decision: rewrite the top, move the old decision into History. Do not open a new ADR for
  the same topic; that splits its history.
- Write one when a choice has two defensible answers and a cost, or when you overrule a default.
- After any ADR change: `uv run blueprint gate render` (it rewrites `docs/adr/INDEX.md`; `adr-index = true` in `[tool.blueprint.gate]`); the gate fails on a stale index.
- Output that contradicts an ADR says so explicitly instead of silently overriding:
  _Contradicts ADR 0029 (two-layer validation), but worth reopening because…_

Ask the owner before recording a decision as accepted; draft it as `proposed`.
