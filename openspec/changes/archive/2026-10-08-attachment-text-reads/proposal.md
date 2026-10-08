## Why

R189's data went in as attachments on research/326 (a2kay-p0h0.34), and two gaps came up:
- a2kay-ywik: a `.jsonl` file is refused as `application/octet-stream` unless the caller sets
  the type by hand.
- a2kay-l4hl: `entities.jsonl` (1.7 MB) and `sentiment_statements.csv` (2.2 MB) are over the 1 MiB
  wire ceiling, so an MCP-only session can list them and never read them. Under the ceiling a
  CSV still comes back as base64, which an agent cannot read.

## What Changes

- `.jsonl` and `.ndjson` are `application/x-ndjson`, which the allowlist accepts.
- `attachment(format="text", lines="A-B")` returns a text attachment's lines A to B as text, at
  most 64 KiB of whole lines per call, with the range returned and the total line count, at any
  file size. A binary attachment is refused for `text`.

- The CLI leaves a JSON flag that is not given out of the call. `a2kay entity attachment` failed on
  every call: its `--bound` default `"wire"` was decoded as JSON.

## Impact

- `services/files/attachments.py`, `core/attachments.py`, `routers/entity.py`, `wire/models.py`, `cli/verbs.py`.
