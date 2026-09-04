# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

This repo is **single-context**: one set of domain docs at the root, no per-package contexts.

## Before exploring, read these

- **`docs/glossary.md`**: the vocabulary. This repo has no root `CONTEXT.md` — the glossary is where
  domain terms are defined, so read it wherever a skill's instructions say `CONTEXT.md`.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in. Numbered files
  (`0026-…` onward) are the decision record; the named files alongside them (`philosophy.md`,
  `node-model-architecture.md`, `primitive-shelf.md`, …) are longer-form design docs on the same footing.
- **`openspec/specs/`**: the behavior specs, one capability per directory. This is where a
  capability's requirements actually live — a skill that reasons about what the system *should* do
  reads here, not from the code.

If any of these don't exist, **proceed silently**. Don't flag their absence; don't suggest creating
them upfront. The `/domain-modeling` skill creates them lazily when terms or decisions actually get resolved.

## File structure

```
/
├── AGENTS.md               ← the working agreement; read first
├── docs/
│   ├── glossary.md         ← vocabulary (this repo's CONTEXT.md)
│   ├── adr/                ← decisions, numbered + named design docs
│   └── design/
├── openspec/
│   ├── specs/              ← per-capability behavior specs
│   └── changes/            ← in-flight change proposals
└── src/a2kay/
```

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a
test name), use the term as defined in `docs/glossary.md`. Don't drift to synonyms the glossary
explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language
the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0029 (two-layer validation), but worth reopening because…_

The same applies to a spec under `openspec/specs/`: a contradiction there is a change proposal,
not an edit. Say so instead of writing through it.
