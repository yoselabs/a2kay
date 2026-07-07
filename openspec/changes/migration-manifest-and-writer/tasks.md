## 1. Manifest model + validator

- [ ] 1.1 Write `tests/services/migration/test_manifest.py` first: an entry round-trips all fields; per-file layout (header + one file per entry); validator fails on missing field, unknown `target_kind`, malformed `source_hash`, duplicate `source_path`.
- [ ] 1.2 Implement `services/migration/manifest.py`: entry + header dataclasses/models, per-file read/write under `entries/`, canonical serialization, and `validate(manifest_dir, ontology)`.
- [ ] 1.3 Implement the `source_hash`-delta reporter: given a manifest + a source root, classify each source file `unchanged` | `changed` | `new`.

## 2. Provenance index

- [ ] 2.1 Write a test: scanning a vault with N provenance-stamped entities yields a `{source_path: uri}` map of size N; entities without `source_path` are absent.
- [ ] 2.2 Implement `services/migration/provenance.py`: one-pass scan of vault frontmatter → `{source_path: uri}`, built once per writer invocation.

## 3. Deterministic writer

- [ ] 3.1 Write `tests/services/migration/test_writer.py` first (the idempotency contract): fresh-vault write creates N; second run of the same manifest creates 0 (all update-or-skip); unchanged `source_hash` → `skip` with no `ChangeEvent` and clean git; provenance (`source_path`+`source_hash`) is stamped on every entity; resume-after-failure (entry 2 fails, re-run completes to 3, no dupes).
- [ ] 3.2 Implement `services/migration/writer.py`: build the provenance index, then per entry resolve create/update/skip (upsert by `source_path`, skip by `source_hash`), delegating to `entity.create`/`entity.update`; stamp provenance frontmatter; per-entry independence for resumability.
- [ ] 3.3 Add the second relation-wiring pass: after all nodes exist, resolve entry `relations` (forward references included); test a forward reference resolves.

## 4. CLI

- [ ] 4.1 Add `a2kay migrate validate --manifest <dir>` and `a2kay migrate write --manifest <dir> [--dry-run]`; `--dry-run` reports per-entry create/update/skip counts and writes nothing.
- [ ] 4.2 Test: dry-run after a real run is all-skip; dry-run on an empty vault plans N creates; both write nothing.

## 5. Definition of Done

- [ ] 5.1 `openspec validate migration-manifest-and-writer --strict` is green.
- [ ] 5.2 Run `make check` (ruff + ruff format + ty + a2lint + pytest) green over all of `src/` and `tests/`.
