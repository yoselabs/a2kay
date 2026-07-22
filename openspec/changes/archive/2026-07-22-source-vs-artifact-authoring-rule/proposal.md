## Why

The `source` and `artifact` kinds now co-exist in the ontology (shipped in
`source-and-decision-kinds`), and they are easy to confuse at authoring time: both are
evidence-link targets. Nothing in the vault tells a human or an agent which to reach
for, so a bibliography entry could be mis-filed as an `artifact` (over-claiming
`documented` strength on a document nobody holds) or a possessed document under-filed
as a `source`. This is the deferred follow-up 4.1 of `source-and-decision-kinds` —
guidance that was out of scope for the ontology change itself.

**Amended 2026-07-22, before implementation.** The original framing of this proposal
did not match what shipped, and building to it would have written a wrong rule:

- It keyed the distinction on **possession** ("a `source` is a citation you have not
  ingested; an `artifact` is a document you actually possess"). The shipped `artifact`
  is `{parent_path}/artifacts/{slug}.md` — a **parent-owned** document with a
  projection. An ID scan you possess is not a produced deliverable, so possession is
  not the line the ontology actually draws.
- It treated captured-proof vs produced-deliverable as settled. `docs/backlog.md`
  records it as **open**, "deferred until the captured-vs-produced line actually
  bites." A seed rule would have settled by implication a question nobody debated.
- It assumed "vault-local content only — no code". The kernel pack **ships** the
  constitution seed (`bootstrap/packs/kernel/constitution.md`, inherited by `k`), so
  the durable fix is a repo change; a live vault's accrued constitution is a separate,
  human-gated edit (see Impact).

## What Changes

- Add the rule to the kernel pack's constitution seed under the **`strength` scope**,
  not `global`. Constitution sections are delivered by heading-matches-a-field
  (`ontology.describe`), and `strength` is exactly the field `source` and `artifact`
  declare — so the rule reaches those two write paths and no others.
- Key it on the axes that actually shipped: **shared-vs-owned** (a `source` is cited by
  many owners and lives top-level; an `artifact` belongs to one parent), **is there a
  file to project** (`artifact` carries a projection; a URL or a book does not), and
  **does this deserve to be found again as a discrete thing** (else aggregate, else do
  not evidence it) — the rule already drafted in `docs/backlog.md`.
- Say what strength means: it describes the evidence, not the author's confidence —
  the same mistake the `statements` scope already forbids, one scope down.
- Cover the `inbox_file` hand-off that `attachment-ingestion` created and left
  unwritten: an adopted file is quarantine, not a citation, and must not be
  evidence-linked until it is triaged into a real entity.
- Stay silent on captured-vs-produced, and pin that silence with a test.

## Impact

- `src/a2kay/bootstrap/packs/kernel/constitution.md` — the seed, so every **new** vault
  gets the rule.
- **A live vault does not pick this up.** The seed is skip-if-exists (it must never
  clobber an accrued constitution), so an existing vault keeps its own file. Landing
  this rule in the real K vault is a separate human-gated edit — deliberately not done
  here, since the real vault is read-only to the agent.
- No ontology, schema, or verb change. No spec delta: constitution content is vault
  data, not a code capability, so this archives with `--skip-specs`.
- Unblocks `migrate-researches-projects`, which wants this guidance landing first.
