## Why

A plain `read` of a body over the 12 KB budget returns its lead and an outline, and a
`section=<id>` read returns one section. `update(body=…)` replaces the body whole. An agent that
edits what it was shown and sends it back deletes every part it was not shown; nothing on the wire
stops it (bead a2kay-p0h0.69). A file-based agent never meets this: Claude's `Edit` replaces one
exact string and leaves the rest of the file alone.

## What Changes

- `update` takes `edits`: a list of `{old_string, new_string, replace_all}`, the argument names of
  Claude's own `Edit` tool. Each `old_string` must occur exactly once in the current body (or any
  number of times with `replace_all`); the edits apply in order, all or none. A miss or an
  ambiguous match is refused (`invalid_argument`) with the edit's index and the match count.
- `edits` and `body` together are refused. Edits run after the version check, so a stale version
  is `version_conflict`, never a miss.
- A read that does not return the whole body (a cut plain read, any `section=<id>` read) returns
  its version with a `~part` suffix. `update(body=…)` with such a version is refused
  (`invalid_argument`, `details.reason == "partial_read"`); every other write strips the suffix and proceeds. A write made with a `~part`
  version that does not send a whole body returns its new version with `~part` too, so chaining
  writes cannot launder it. `force` does not bypass the refusal: it is a data-loss guard, and a
  clean version is one `section='*'` read away.
- No new verb: MCP, HTTP and CLI all get `edits` from the one `update`.

## Impact

- Spec: entity-crud, two added requirements.
- Code: `src/a2kay/core/body_edits.py` (new), `src/a2kay/routers/entity.py`,
  `src/a2kay/services/entity_view.py`, `src/a2kay/wire/models.py`.
- Known limit: a read without `sensitive` writes a link to a withheld entity as `[[type/id]]`; an
  `old_string` quoting that masked text does not match the stored text and is refused.
