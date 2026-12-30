---
id: 0104
title: An agent reply is sent once, and its row lists are TSV
statement: An agent reply is its text alone, and its row lists (find rows, read outlines) are one TSV string; the command line prints the same unless --json, and the owner API and spoke keep JSON objects.
concerns: [mcp]
status: accepted
decided_by: agent
updated: 2026-11-12
---

# 0104 — An agent reply is sent once, and its row lists are TSV

## Context

The owner (2026-11-11) found tool replies spending tokens on JSON syntax. A live audit (a2kay-6cwt, key bytes per reply from the live
vault) found two causes that need no change of meaning: every successful reply crossed the wire twice, as the text block and as a
`structured_content` copy 4-13% larger; and a row list repeated every key name on every row (`ref`, `type`, `title`, `match`, `status`).

## Decision

1. **A successful reply on the agent surface is the text block alone** (a2kay-6cwt.17). `structured_content` is not sent. The CLI
   endpoint, the owner API and the internal spoke keep it: they read it. An error keeps both, because its text leaves out `retryable`
   and cuts long details.
2. **A row list is one TSV string** (a2kay-6cwt.9): the `items` of a `find` page, and of each question of a batch `find`'s
   `results`, is the shelf's `page-tsv` form: a JSON envelope (`next_cursor`, `total`, …), `items` a string of a header line and one
   row a line, and `_items_format: "tsv"`. The header is the union of the rows' keys; an empty cell is a key left out. A nested value
   (`passages`, `related`, `fields`) stays inline JSON in its cell, and a cell holds no raw tab or newline. The `find` description says so
   in one sentence. Only those two places change: `catalog.items` and every other reply keep their shape.
3. **A row leaves out what the agent has** (a2kay-6cwt.10): its `type` when its `ref` says it (the part before the slash), and its
   `match` when it is `name` or `text`, the matches `total` counts. A blank match is a match; `partial` and `related` rows keep
   theirs. The `find` description says so. This reverses a2kay-6x01.32's "compact rows keep type, match, missing" for `type` and for
   a full `match`; the owner agreed to both on 2026-11-12.
4. **A batch's refusals say what they repeat once** (a2kay-6cwt.13): an item's refusal message leaves off the `code` it starts with, and
   when two or more items are refused and all carry the same `hint`, the hint is the call's, beside `results`. Results stay one per
   item, in order. The unknown-argument hint already names the item's flat shape (a2kay-ba8o.51).
5. **An outline is one TSV string** (a2kay-6cwt.19): `heading, level, chars, id`, the id left blank when it is the heading's slug,
   because `read(section=…)` takes a heading in any case. A repeated heading's later section (`notes-2`) and a `lines:A-B` part keep
   their id. The read description says so.
6. **The command line prints what an agent's reply carries** (a2kay-6cwt.16): `a2kay find`, `a2kay read` and every verb print a row list as
   the TSV string and a batch's shared hint once; `a2kay --json <verb>` keeps the row objects. The server's CLI endpoint still answers the
   CLI process with objects, which the CLI process renders; `--json` is the pin for a script that parses them.
7. **Consumers other than an agent or the terminal keep objects.** The encoder is chosen where the surface is built (`LeanReplyMiddleware(tsv=True)`),
   never sniffed from the caller; jobs over the spoke and the owner's browser read `items` as a list.

8. **A counter the reader already has is left out** (a2kay-6cwt.11): a page's `total` when it shows every row (no `next_cursor`, `0 < total <= rows`),
   its `related` count (the rows marked `match: related` say it), a catalog's `total` beside as many items, and an `asks` section that counts none.
   `total` stays where rows are left, and where it is `0` (how a reply says nothing matched). The owner API, the spoke and `--json` keep every
   counter; a job pages by them.

9. **A read's links are one TSV string** (a2kay-6cwt.21): `ref, title, edge, dir`, and a mention row's `text` only where the ref does not say it
   (an alias, or a target still pending). The body holds each wikilink as written and the row names it by ref, so the text was a copy.
   Not done, on the numbers: defaults stay filled in `fields` (a `status: accepted` is 18 B a read, and absence-means-default would change
   what every consumer, job and the owner UI may assume), and an ancestor keeps its title (about 45 B, and the one thing that says where an
   entity sits without a second read).

10. **What two reading runs of the real vault changed** (a2kay-nyu8 and the a2kay-6cwt readability runs): an incoming mention row's `text` is compared with
   the entity READ, not the row's ref; a read that cut link rows says `links_cut: N`; a miss's `words` leave out function words and a miss of unknown
   words whose rows are all weak sends none; `summary` leaves out the field `when` shows, and a midnight `created` is its date; a batch refusal names
   its place (`refs[2].aspect`); the find description says a cell escapes `\t \n \r \\` and names the four columns. The tool list budget went to
   12,500 B for those clauses (owner, 2026-11-13). A mention link row is left out where a field or another edge already links that ref the same way, and a passage that restates the row's title is no passage (run 3). Open: the shelf codec escapes JSON cells too (a2kay-2i3m); a text find's `related` and `passages`
   cells are 82% of its rows (a2kay-ztek).

## Options not taken

- A new wire format of our own (plain text, no JSON envelope): the shelf already owns this one, with its escaping contract.
- TSV for every list (`catalog.items`, `results` of a batch read, `links`): the rows there are not flat; each gets its own ticket.
- Sending only the structured copy: a host that reads the text block (the MCP spec's back-compat rule) would lose the reply.

## Consequences

- A find page costs about a tenth less on flat rows and more on compact ones; nested cells save nothing.
- A test or job that reads an agent-surface row list back uses `tests/_helpers.untsv`; the shelf's `mcp-steps` reads only the structured
  copy, so the use-case harness has a local reader until the shelf's `result_of` falls back to the text block.
- Not measured: tokens (bytes only), and how each host's model reads the TSV string.

## History

- 2026-12-30: renumbered from 0085 to 0104 to resolve a duplicate id; the earlier-added decision keeps its number.

- 2026-11-12: accepted by the agent implementing a2kay-6cwt.17 and .9, for the owner to review; the owner asked for TSV on MCP only,
  JSON on the API (2026-11-11).
