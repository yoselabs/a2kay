## Why

`services/projection.py` owns the **managed body region**: projected markdown lives between sentinel
comments and is replaced whole on each run (idempotent), while human prose outside the sentinels is
preserved. The structural machinery — `replace_region` (find-or-append, replace-in-place, preserve
prose, guarantee one marker pair) and `_neutralize_sentinels` (defuse markers embedded in untrusted
content so they cannot corrupt the region) — is the **managed-block** pattern that direnv, terraform,
and shell-rc tooling all ship. It is deep (the embedded-marker corruption class is real) and obviously
reusable beyond a2kay.

This is the `managed-region` **born-now** primitive from the micro-software strategy (deep + obvious
external reuse — it skips the shelf). The only a2kay-specific parts are the sentinel *strings*
(`<!-- a2kay:projection start/end -->`) and the *escape format* (`(escaped)` before `-->`, legible in
HTML comments) — those stay in `projection.py` as policy. The marker-agnostic structural core leaves.

## What Changes

- **Add `a2kay.core.managed_region.replace_region(body, region_content, *, start_marker, end_marker,
  escape=None)`** — the marker-agnostic structural primitive: append-when-absent, replace-in-place,
  preserve prose, guarantee one pair, and (when `escape` is supplied) neutralize embedded markers first.
  Stdlib-only, no a2kay coupling — a `packages/` graduation candidate from birth.
- **Rewire `projection.py`** — keep `PROJECTION_START`/`PROJECTION_END` and `_neutralize_sentinels`
  (a2kay's marker + escape policy); `replace_region` becomes a thin wrapper that calls the primitive
  with a2kay's markers + escape. Behavior byte-for-byte unchanged.
- **Pin the primitive's contract** as a new `managed-region` capability (idempotent, prose-preserving,
  one-pair-guaranteed, embedded-marker-safe).

## Capabilities

### New Capabilities
- `managed-region`: the marker-agnostic idempotent managed-block primitive — append/replace/preserve
  prose, one marker pair, caller-supplied escape for embedded markers.

## Impact

- **Code**: new `src/a2kay/core/managed_region.py`; `projection.py` loses the structural body of
  `replace_region` (keeps a thin wrapper + its marker/escape policy). Behavior-preserving.
- **Tests**: new `tests/core/test_managed_region.py` (the primitive with arbitrary markers +
  escape). The existing `tests/services/test_projection.py` (a2kay markers) is the behavior-preserving
  regression guard, unchanged.
- **Primitive shelf**: `managed-region` moves from BORN NOW to PROMOTED (call site: `projection.py`).
- **Dependencies**: none.
- **Out of scope**: changing the sentinel strings or the escape format (a2kay policy); a `packages/`
  move (in-repo T0 primitive until a real second consumer — see the strategy's graduation map).
