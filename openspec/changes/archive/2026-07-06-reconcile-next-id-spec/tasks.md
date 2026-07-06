# Tasks

## Spec

- [x] REMOVE the `next_id allocates the next free id for a type` requirement from `surface-reconciler` (archive syncs the delta into the baseline)

## Verify

- [x] `openspec validate --strict reconcile-next-id-spec` passes
- [x] After archive: `grep -rn next_id openspec/specs` returns only legitimate "removed verb" mentions (mcp-surface), no requirement describing it as live
- [x] `openspec validate --specs --strict` all green (baseline still valid)
- [x] No code change needed — `next_id` verb already absent; existing test invariants stay green (spot-check `test_mcp_surface_invariant.py`)
