Tests-first (AGENTS.md §2). Small change: one seed edit, one test file, no `src/` logic.

Follow-up 4.1 of `source-and-decision-kinds`. The proposal was amended before
implementation because its framing did not match the shipped ontology — see its
"Amended" block.

## 1. The rule

- [x] 1.1 Test: the kernel seed carries a `strength` section keyed on ownership and
      projection (the settled axes), not possession.
- [x] 1.2 Test: `ontology.describe` delivers the rule to both `source` and `artifact`,
      and to neither a kind that declares no `strength` field.
- [x] 1.3 Test: the seed stays silent on captured-vs-produced, so an open ontology
      question is not settled by implication. Silence is the assertion, so this test is
      what notices if the distinction is later slipped in as prose.
- [x] 1.4 Add the rule to `bootstrap/packs/kernel/constitution.md` under `## strength`.

## 2. Close out

- [x] 2.1 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1).
- [x] 2.2 Record in `docs/backlog.md` that landing this in the *live* K vault is an
      outstanding human-gated edit (the seed is skip-if-exists and will not reach it).

## Notes

- An HTML-comment caveat naming the open question was tried inside the seed and
  removed: `constitution.parse` keeps comments in the delivered body, so it would have
  reached every `source`/`artifact` write as noise. The caveat lives in
  `docs/backlog.md`, where it already was.
- No spec delta — constitution content is vault data, not a code capability. Archive
  with `--skip-specs`.
