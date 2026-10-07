## 1. Exact-text body edits

- [x] 1.1 Tests: one edit applies; `replace_all` replaces every match; a miss and a double match
      are refused with index and count; a failed second edit writes nothing; `edits` with `body`
      is refused; an empty `old_string` or `edits=[]` is refused; a stale version is
      `version_conflict` first; over MCP.
- [x] 1.2 `core/body_edits.apply_edits`; `update(edits=…)` resolves edits to a body inside the
      write lock, after the version check.

## 2. A body write needs the whole body read

- [x] 2.1 Tests: a cut read and a `section=<id>` read return `~part`; `section='*'` and a read
      that fits do not; `body` with `~part` is refused, `force` too; `fields`, `edits` and
      `delete` with `~part` succeed; a write made with `~part` returns `~part`.
- [x] 2.2 Mark the version in `entity_view`; strip and enforce in `update` and `delete`.
- [x] 2.3 `update` and `read` descriptions name both rules; MCP tool snapshot.
- [x] 2.4 `make check` green.
