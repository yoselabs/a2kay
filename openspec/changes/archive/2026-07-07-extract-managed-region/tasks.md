## 1. The primitive (TDD)

- [x] 1.1 Write `tests/core/test_managed_region.py` first (RED): with ARBITRARY markers (`<<S>>`/`<<E>>`),
  cover append-when-absent (+ prose above preserved), replace-in-place (+ prose outside preserved),
  idempotency (one pair, second run == first), empty-body, and embedded-marker neutralization via a
  supplied `escape`. Watch it fail (no module).
- [x] 1.2 Add `src/a2kay/core/managed_region.py` with `replace_region(body, region_content, *,
  start_marker, end_marker, escape=None)`. Watch the test go green.

## 2. Rewire projection.py

- [x] 2.1 In `projection.py`: import `managed_region`; keep `PROJECTION_START`/`PROJECTION_END` and
  `_neutralize_sentinels` (a2kay marker + escape policy); make `replace_region` a thin wrapper calling
  the primitive with a2kay's markers + escape. Remove the moved structural body.

## 3. Verify

- [x] 3.1 `make check` green — `tests/services/test_projection.py` (a2kay markers) is the
  behavior-preserving regression guard; the new test covers the primitive.
- [x] 3.2 `openspec validate extract-managed-region --strict`.
- [x] 3.3 Primitive-shelf ledger: move `managed-region` from BORN NOW to PROMOTED (module
  `a2kay.core.managed_region.replace_region`, call site `services/projection.py:replace_region`).
