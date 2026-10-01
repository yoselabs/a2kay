## Why

strict-kind-fields kept reading `required_relations`/`allowed_relations`, and the migration code
kept reading a top-level `k_source` and `source_path`, so kay-vault's older copies would keep
working while they were migrated. kay-vault is migrated (doctor exits 0, no old spelling left).
Alex, 2026-10-01: backward compatibility is redundancy that lowers the quality of the code and
of the data owned later. One spelling each.

## What Changes

- `required_relations`/`allowed_relations` and `RelationSpec` are removed. A definition carrying
  them gets the meta-schema finding and its old keys are ignored: no composition, no links.
- Migration provenance is read from `extra` only.
- A triggered job reads `node_uris` only.

## Capabilities

### Modified Capabilities

- `ontology-engine`: the old relation keys are not read.
- `job-scheduler`: one argument spelling.

## Impact

A vault whose kind copies still carry the old keys loses their composition until they are
refreshed; the doctor reports each one.
