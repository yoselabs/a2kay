## Context

`read` had one cap, `READ_BODY_CHARS = 24_000`, tested against `len(body)` before
serialization (`core/sections.budgeted`). The spike (`docs/research/mcp-feedback/spike-read-size.md`)
predicted project/155 would read at ~22K and called it fine; the review measured what agents
pay: ~6-9K tokens. The wire is compact JSON, UTF-8, non-ASCII not escaped (measured over the
in-memory fastmcp client: a 7,700-char Cyrillic+English body is 12,402 bytes as a JSON string).

## Decisions

### D1. The unit is UTF-8 bytes of the serialized response

The client limit is in tokens; bytes track tokens more evenly across scripts than chars do:
English prose is ~4 bytes a token, Cyrillic ~2 bytes a char at ~2.3-3 chars a token (~5-6 bytes a
token), dense JSON ~3 bytes a token. A char budget lets a Cyrillic body cost twice the tokens of
an English one; a byte budget keeps the worst case within ~1.5x. It is also the unit the cold-vault
contracts already measure (`Answer.nbytes`), so the budget and its tests speak one language.
Every cut in `core/sections.py` is measured as `wire_len(text)`: the bytes `text` takes inside a
JSON string (escapes included).

### D2. `READ_BYTES = 12_000` for the whole response

- The reads agents called too fat were ~20-30 KB (5.5-9K tokens). The average call in the four
  reviews was ~2K tokens (40-45K tokens over ~20 calls).
- The cold-vault budgets: an ordinary read ≤ 8,000 B (q03), find pages 6,000-8,000 B, the old big
  read ceiling 30,000 B (q04).
- 12 KB is 2.4K-4K tokens: at most twice the average call, a third of Claude Code's ~10K-token
  warning even at 3 bytes a token, and well inside its 25K hard limit. A body of ~9-10 KB (about
  1,500 English words) still reads whole in one call.

The envelope (fields, ancestors, links, meta) is measured first; the body gets what is left.
Fields are never cut; an envelope alone over the budget still yields lead + outline, not an error.

### D3. Over the budget: lead + outline that itself fits

- The outline rows are measured as the wire carries them (`{"id":…,"heading":…,"level":…,"chars":…}`).
  While lead + outline exceed the room, the deepest heading level folds into its parent (a
  parent's `chars` already counts its subtree, and reading the parent lists them). If one level
  is still too big, the outline becomes line parts of the whole body. Every byte of the body stays
  reachable through some id, transitively.
- When the text before the first heading is longer than the lead, it is listed as line parts at
  the head of the outline, so it is reachable too.
- `chars` stays characters: it is a size hint for the agent, not a budget.

### D4. Lead rule, `LEAD_BYTES = 1_500`

Skip blank lines, thematic breaks (`---`, `***`), HTML comments and a stray YAML block
(`---` / `key: value` lines / `---`) at the top. The lead never takes more than the room the
envelope left: a large `fields` (an import blob in `extra`) shrinks the lead, not the budget. Then take
paragraphs (blank-line blocks) in order:
- stop at a heading once a prose paragraph is in hand — the author's own lead stays the lead;
- stop before a paragraph that would pass `LEAD_BYTES`;
- a first prose paragraph longer than the budget (a giant table, one long line) is cut at a line
  boundary, else a word boundary.
So an h1-first body leads with its title, the first section heading and its first paragraph;
a heading-less transcript leads with its opening turns. 1,500 B is ~2.5x the intro's 600-char prose
snippet (`_L0_PROSE_CHARS`) and ~350 English tokens: enough to say what a document is.

### D5. A named section read is lean; no new parameter

`read(ref, section=<id>)` returns `ref, type, id, title, sensitivity?, section, meta{version,
truncated?}, body, outline?`. The agent opens a section after a plain read, so it has the
fields and links already; `version` stays so an `update` can follow. A parameter to ask for
the envelope again would cost description bytes for a call the plain read already answers.
`EntityRead` keeps one type (the spoke rehydrates it; jobs read `.fields` from plain reads only):
`section` is set, and the empty `fields`/`ancestors`/`links` are left off the wire.
A section's budget is `READ_BYTES` minus its lean header; line parts are sized to
`READ_BYTES − 1,000` so any part comes back whole in a section read.

### D6. `section="*"` unchanged

Full entity, full body: `version_conflict.details.current` and the CLI migration depend on it.
In-process callers that rewrite or carry a body now pass it too (`project_attachment` would
otherwise write a cut body back).

## Risks

- A body over ~2 MB yields more line parts than fit 12 KB; the outline is then over budget. The
  vault's largest body is 1.23 MB (~110 parts, ~6 KB).
- `mask_withheld_links` runs after the cut and can change the body's size by a few bytes per
  withheld link.
