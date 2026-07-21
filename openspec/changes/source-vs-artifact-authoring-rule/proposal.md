## Why

The `source` and `artifact` kinds now co-exist in the ontology (shipped in
`source-and-decision-kinds`), and they are easy to confuse at authoring time: both are
evidence-link targets, but a `source` is a citation you have *not* ingested (you read
*about* it) while an `artifact` is a document you actually possess. Nothing in the
vault tells a human or an agent which to reach for, so a bibliography entry could be
mis-filed as an `artifact` (over-claiming `documented` strength) or a possessed
document under-filed as a `source`. This is the deferred follow-up 4.1 of
`source-and-decision-kinds` — vault-local, human-gated guidance that was out of scope
for the ontology change itself (per that change's design.md Risks).

## What Changes

- Add a short `source`-vs-`artifact` authoring rule to the vault's
  `.a2kay/constitution.md`: when to use each kind, keyed on possession
  (do you hold the document?) and the resulting evidence strength
  (`source` → `corroborated`, `artifact` → `documented`).
- Vault-local content only — no code, no ontology, no schema change. The kinds and
  their strengths already ship; this is authoring guidance layered on top.

## Impact

- `.a2kay/constitution.md` in the target vault(s) — human-gated edit.
- No `src/` changes. No spec delta expected (constitution content is vault data, not a
  code capability), so this likely archives with `--skip-specs`.
