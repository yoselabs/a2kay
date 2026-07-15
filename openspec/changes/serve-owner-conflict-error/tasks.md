## 1. Detect the lock-held condition

- [x] 1.1 Write the test first: opening an instance's stores while another process (or a
  held lock fixture) owns the DuckDB write lock SHALL raise a **typed, recognizable**
  "owner conflict" condition — not a bare `duckdb` error bubbling up. Assert an unrelated
  boot failure (e.g. a corrupt/unreadable derived file) does **not** map to owner-conflict.
- [x] 1.2 Classify the DuckDB lock-acquisition failure at the store-open boundary (where
  `duckdb_sidecar.connect` opens the first writer connection) into a typed owner-conflict
  error carrying the instance/vault identity. Match narrowly on the lock-held signature so
  other IO/permission errors are not misclassified.

## 2. Clear refusal at serve boot

- [x] 2.1 Write the test first: `serve` boot under an owner-conflict SHALL exit with the
  friendly message (naming the vault/instance and stating "one session at a time until
  multi-session lands") and a non-zero exit, **not** an unhandled traceback. The single-
  session happy path is unaffected.
- [x] 2.2 Handle the typed owner-conflict at the serve entrypoint: print the human-readable
  message to the transport/stderr and exit cleanly. Keep every other startup error path
  untouched.

## 3. Known-limitation note

- [x] 3.1 Record single-session-only as a known limitation (README / CLAUDE / serve docs):
  one live session per vault until `serve-local-owner-bridge` lands; a second session will
  refuse with the clear message — this is expected, not corruption.
