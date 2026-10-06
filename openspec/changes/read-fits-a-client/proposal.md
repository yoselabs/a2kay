## Why

The 2026-10-06 cold-agent review (agents A, B, D, E) found that `read` breaks the promise its
description makes ("a long body comes back as its lead and an outline"):

- `read(project/155)` came back whole at ~6-9K tokens, `decision/178` at ~5.5K and
  `journal/2026-07-13` at ~7K, while `research/326` came back as lead + outline. Agents could
  not predict which they would get.
- A truncated read could open with an empty lead (`"---\n\n"`) or a bare title line.
- Every `section` read re-sent the fields, links and link counts (~1.5K tokens) the agent had
  just read.

Root cause: the cap was `READ_BODY_CHARS = 24_000`, applied to `len(body)` alone. It counted
neither the fields and links around the body, nor JSON escaping, nor the bytes a non-ASCII
character costs. project/155's body is 21K chars, under the cap; with its envelope and escaping
its response was ~25 KB. research/326's body is ~25K chars, just over. The lead was "the text
before the first heading", so a separator line counted as a lead.

## What Changes

- **One budget on the whole response.** A plain `read` stays within `READ_BYTES = 12_000` UTF-8
  bytes of the JSON the client receives, fields and links included. Over it, the body becomes the
  lead and an outline (`{id, heading, level, chars}`), folded and, past that, replaced by line
  parts so the outline itself fits.
- **The lead is never empty.** Blank lines, thematic breaks and HTML comments at the top are
  skipped; the lead is the author's opening prose, or when there is none before the first
  section, the first paragraph(s) with the headings above them, up to `LEAD_BYTES = 1_500`.
- **A section read is lean.** `read(ref, section=<id>)` returns `ref`, `type`, `id`, `title`,
  `section`, `meta.version` and that part of the body (budgeted the same way), without
  `fields`, `ancestors`, `links` or `link_counts`. No new parameter: the plain read carries those.
- **`section="*"`** still returns the whole entity with the whole body.
- In-process callers that rewrite or carry a body (`project_attachment`, `profile_regen`,
  `match_evidence`, the delta carry) read with `section="*"`, so a tighter budget never feeds
  them a cut body.

## Capabilities

### Modified Capabilities

- `entity-crud`: "A long body reads as its lead and an outline" and "Read returns the entity".

## Impact

- `core/sections.py` (budgets in wire bytes, lead rule, byte-folded outline),
  `services/entity_view.py` (whole-response budget, lean section shape), `wire/models.py`
  (`EntityRead.section`), `routers/entity.py` (description), jobs and `cli/delta.py`
  (`section="*"`), `tests/coldvault/questions.yml` (q04/q04b tightened).
- Out of scope: the journal's repeated sections are in its file, not the rendering (the
  renderer emits `entity.body` once); decision/178's `revisit_trigger` twice is a fields issue.
