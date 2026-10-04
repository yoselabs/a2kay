## Why

An agent that gets an error has to decide from the envelope alone: fix the input, re-read and
retry, or give up. Today the envelope's real code is ad hoc: `type` is a Python class name,
and the thing that says what went wrong is a free string in `details.reason` (29 fixed
strings plus one copied from a validation finding, most under one `ValidationError` class;
several raise sites carry none). A malformed file
raises `FrontmatterError`, a `ValueError`, which escapes typed handling and reaches the agent
as a masked tool error. A lost `if_version` race writes a `.conflict.*.md` sibling into the
vault that nobody reads and the agent cannot see, instead of handing back what won.

## What Changes

- **BREAKING** Error envelope v2 = `{code, message, hint, retryable, details, envelope_version}`.
  `type`, `kind`, `base_kind` and `cause` leave the wire; `kind` stays a class attribute that
  drives HTTP status and CLI exit code. `envelope_version` becomes `"2"`.
- `code` is a required class attribute of every typed error, enforced at class definition,
  like `kind` is today. One class per code.
- The envelope and the `code` rule are promoted to the `a2effect` shelf package (new tag),
  not wrapped inside a2kay.
- One catalogue: every code, when it fires, its `details` fields, and whether it is
  retryable. The consumer subset is the one fixed in the owner's decision (16 codes), plus
  the refusals main already returns as reasons (`invalid_filter`, `bad_order`,
  `cursor_mismatch`, `unknown_section`, `duplicate_value`, `vault_locked`), each keeping its
  word as its code; the operator-only codes cover CLI, ontology and job verbs.
- **BREAKING** `details.reason` is removed everywhere. Each of today's reason strings maps to
  a catalogue code.
- **BREAKING** A version conflict returns the current entity and its version in
  `details.current` on `delete` and `move` too (main does it for `update` already). No
  `.conflict.*.md` sibling file is written, ever.
- Any failure to parse an entity file (frontmatter, YAML, fence) surfaces as
  `entity_unreadable{ref, cause}`, never an untyped error.
- An untyped exception reaching the MCP boundary becomes `internal_error` with a trace id,
  not a masked tool error.
- A typed error raised through the job spoke reaches the job as a typed exception carrying
  the envelope, so a job can branch on `code`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `self-correcting-errors`: errors carry a catalogue `code`, not a `reason` string; the
  envelope v2 shape; unparseable files and untyped exceptions are typed.
- `optimistic-concurrency`: a conflict returns the current entity; no conflict file.
- `entity-crud`: the id-collision, missing-entity, delete-refusal and update-precondition
  wording moves from `reason` to `code`.
- `validation-service`: a blocking result raises `validation_failed{findings}` (or
  `link_target_kind`); child-composition rejections use catalogue codes.
- `mcp-surface`: every error an MCP tool returns carries a code from the catalogue.
- `fastmcp-native-composition`: the preserved error-envelope surface is envelope v2.

## Impact

- Shelf: `a2effect` 0.2.0 (envelope v2, required `code`). a2kit and a2web pin 0.1.0 by tag
  and are unaffected until they bump.
- Code: `core/typed_errors.py` (one class per code), every `details={"reason": ...}` raise
  site (about 25 files), `core/version.py` (conflict path deleted), `core/frontmatter_io.py`
  callers on the read path, `mcp/server.py` error wrap, `services/jobs/spoke_client.py`.
- Tests: the frozen envelope and kind snapshots in `tests/test_preservation_surfaces.py` and
  `tests/test_fastmcp_server.py` are replaced by v2 snapshots.
- Agents and skills that match on `details.reason` or `type` must match on `code`.
- Order: lands after `links-as-values`, before `mcp-wire-v2`.

## Order

Depends on `links-as-values`; followed by `mcp-wire-v2`. Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
