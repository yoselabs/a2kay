## Why

K holds 586 call transcripts under `Calls/` and the vault holds none, because no kind
describes one. `migration-runbook.md` §3 maps a call only when a project stage links it
(→ `signal`), and §7.5 names "Inbox/Calls migration" as the trigger to settle this.

`signal` cannot absorb them. Its `file_pattern` is `{parent_path}/signals/{slug}.md`, so
every signal needs a parent — and measured over the corpus, **315 of 586 calls name no
project at all**. There is nothing to nest them under, and inventing a parent to hold them
would be a folder pretending to be a subject.

The two things are also different claims. A call is a *fact*: this conversation happened,
at this time, for this long, and here is what was said. A signal is a *reading* of one —
an atomic observation somebody derived. Folding the fact into the reading loses the
distinction that makes evidence links mean anything: a signal should be able to cite the
call it came from.

Measured over `~/Documents/Knowledge/Calls` on 2026-09-19:

| | |
|---|---|
| call `.md` files | 586 (audio excluded — `.wav` never migrates) |
| transcript body | 12.9 MB · median 20776 chars · none empty |
| carry the recorder's frontmatter | 574 |
| malformed frontmatter | **0** (the 107 in `a2kay-lgl` are all outside `Calls/`) |
| name a project | 271 — 184 in the vault, 87 in K only |
| name no project | **315** |

## What Changes

- A new top-level `call` kind in the **kernel** pack. Recording conversations is not a
  consultancy convention; it belongs beside `journal` and `note`, not in `k`.
- `body: expected`. The transcript **is** the content — this is the archetype the
  `body-policy-per-type` work was built for, and the first kernel type where an empty body
  means the entity is a stub.
- `file_pattern: Calls/{yyyy}/{mm}/{slug}.md`, the slug being the recording's UTC start
  (`2026-08-20_16-30-33Z`) exactly as K names the file. Identity is the instant, so a
  re-import cannot mint a second entity for one recording.
- `supports_statements: true`, so a claim made on a call is attributable to the speaker
  through the existing `attributed_to` / `evidence` ladder.
- **The date-derived placeholder rule reads a prefix, not a whole id.** `{yyyy}/{mm}`
  currently thread only from an id that is *exactly* `YYYY-MM-DD` (`journal`). A call id
  carries a time after the date, so the rule is widened to a `YYYY-MM-DD` prefix followed
  by a separator or the end of the string. `journal` is unaffected — its ids still match —
  and this is the AGENTS.md §2 rule that a reader over source accepts every spelling.

**Links are plain `list[string]` reference fields, not declared relations.** A declared
relation is *composition*: `EntityType.composition()` reads `allowed_relations` on any
shape, so declaring `project` there would assert that a project is a child of a call. A
call refers to a project; it does not contain one. Reference fields already become
`references` edges through the indexer, with `origin: frontmatter_ref` — an authored,
typed-by-field link, which is what the body-links decision asked frontmatter to carry.

**Not in scope, and deliberately dropped on import:** K's enricher also writes `mentions`,
`events` and `action_items`. Those are *derived readings*, which runbook D5 says never to
migrate as themselves — they are what `signal`, `decision` and statements are for, and
promoting them is a later judgment pass, not a field.

**One measured hazard, recorded here so the import does not repeat it:** 25 calls carry a
project slug whose number contradicts K's own folder for that number — `052-aoc-ai-adoption`
×14 where K's 052 is `052-deployment-platform`, `146-Pied Piper Hotels-payments` ×3 where K's 146 is
`146-bmo-companion-gift`. The enricher wrote a plausible name onto a number it never
checked. An importer MUST match on number **and** name and leave a mismatch unresolved
rather than guessing; a wrong link is worse than a missing one.

## Impact

- One new kernel ontology file + template; `kernel/pack.yml` gains `call`. `k` extends
  kernel, so it inherits the kind with no change of its own.
- `_DATE_ID_RE` widens from full match to prefix. Every existing `journal` id still
  matches; no other type reads it.
- No new machinery: no `file_pattern` change, no new field type, no gate change.
- Specs touched: `bootstrap-ontology`. Bead: `a2kay-lgl.1`.
