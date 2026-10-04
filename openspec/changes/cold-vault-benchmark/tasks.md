## 1. Fixture

- [x] 1.1 `build_cold_vault(root, seed=7)` -> `Manifest`; anchors, seeded filler, fictional names
- [x] 1.2 The traps: aliases for renumbered ids, omitted defaults, a 90K body, one migration stamp, unquoted dates, canaried sensitive entities
- [x] 1.3 `test_fixture_shape.py` asserts each trap is still present

## 2. Contracts

- [x] 2.1 `questions.yml` with q03 q05 q06 q09 q14 q17 and probes p01 p05 p06 p09
- [x] 2.2 `_ask.py` calls one tool and returns the parsed result and its byte size
- [x] 2.3 `_legacy.py` maps `find`/`read`/`intro` onto today's tools
- [x] 2.4 `CAPABILITIES` ratchet; unmet `needs` run as `xfail(strict=True)`
- [x] 2.5 Canary sweep over every response (`test_privacy.py`)
- [x] 2.6 Warm the search index (build + `embed_pending`) before the first text question

## 3. Gate

- [x] 3.1 `--dist loadgroup` in the Makefile test targets
- [x] 3.2 `make check` green; `openspec validate cold-vault-benchmark --strict`
