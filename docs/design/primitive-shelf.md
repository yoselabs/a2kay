# Primitive shelf

The living ledger of **candidate primitives** — small, reusable pieces of substrate glue that a2kay
would rather *not care about*. It is the process half of the micro-software strategy (the full method
+ software tree live in `openspec/changes/add-micro-software-strategy/design.md`; the lifecycle rules
are specified in `openspec/specs/primitive-shelf/spec.md` once archived).

**Consult this file before hand-rolling a private helper.** If the pattern is already here, increment
its sighting count instead of writing a second copy.

## Lifecycle (rule of three)

```
1st use  →  write it inline. Do NOT name it here.
2nd use  →  SHELVE: name + BOTH call sites + the "stop caring about X" line. Do NOT extract yet.
3rd use  →  PROMOTE-REVIEW: extract into a T0/T1 module, refactoring ALL sites together.
            (A trigger for a decision, not an auto-extract — confirm the module is DEEP and the
             shared shape is clear. Decline if it would be shallow/leaky.)

born-now (skip the shelf):  fixes a correctness bug  |  deep + obvious external reuse
eviction:  sat at count≥2 while the uses DIVERGED → drop it (coincidence, not a primitive).
```

Recording **call sites** is load-bearing: promotion refactors every site at once, and eviction needs
both sightings side by side to see that the shared core is trivial.

---

## PROMOTED (extracted, shipped)

All three have left a2kay: they are shelf packages now, pinned by git tag in `pyproject.toml`, and
a2kay imports them like any other dependency. The `import` column is what a call site actually reads.

| primitive | import | stop caring about | call sites |
|---|---|---|---|
| `atomic-write` | `from atomic_io import atomic_write_text` | partial writes / crash-torn files (tempfile → fsync → `os.replace`) | `core/frontmatter_io.py:write` · `services/ontology_store.py:_persist` |
| `DuckDBSidecar` | `from duckdb_sidecar import connect` | DuckDB connect boilerplate (target normalize · mkdir parent · `":memory:"` passthrough) | `services/graph_store.py:open` · `services/audit_store.py:open` · `services/search/index.py:open` · `services/jobs/history.py:open` |
| `managed-region` | `from managed_region import replace_region` | idempotent, prose-preserving machine-owned block between markers (direnv/terraform pattern) | `services/projection.py:replace_region` |
| `frontmatter-coerce` | `from a2kay.core.coerce import opt_str, str_seq` | a malformed frontmatter value taking down a whole-vault walk — it is dropped, never raised | `services/graph_indexer.py:_identity_keys` (×2) · `services/graph_indexer.py:index_vault` · `services/search/index.py:_identity_rows` (×2) |

`atomic-write` was **born now** (bug ① — `ontology_store._persist` truncated a type definition on a
mid-write crash) and has since reached 2 confirmed sites. `DuckDBSidecar` was promoted from the
design's "thin helper" slot with 4 confirmed call sites (the four sidecar stores' `open`).

This section said, until 2026-09-12, that all three "ride inline in `a2kay.core`" and "graduate to
`packages/` only on a real second consumer". Both halves were wrong: they had already graduated, and
the second-consumer rule is not the shelf's — Article VII promotes in the moment, with no second
consumer required. The rule of three above governs extraction **inside a2kay**; it is not the bar for
reaching the shelf.

## BORN NOW (extract on first real use — not yet built)

*(empty — `atomic-write` and `managed-region` both graduated to PROMOTED.)*

## SHELVED (count = 2 — watched, not extracted)

| primitive | stop caring about | call sites | note |
|---|---|---|---|
| `eventlog` | append-only DuckDB + JSON payload log | `services/audit_store.py` · `services/jobs/history` | folds into the `DuckDBSidecar` helper (dry-store-lifecycle change) |
| `json-coerce` | `Path`→str / `datetime`→isoformat for JSON columns | `services/audit_store.py` · `services/jobs/history` | very tiny — may never clear the deep-module bar; watch for a 3rd, divergent site |

## WATCH (count = 1 — one sighting, noted so the 2nd is recognized)

| primitive | stop caring about | site |
|---|---|---|
| `rank-fusion` | reciprocal rank fusion (k=60) | `services/search/query.py` |
| `procrun` | subprocess + timeout + rlimit + sentinel-marked stdout | `services/jobs/runner.py` (tangled with trust — see `dirtrust`) |
| `redact` | payload field redaction | `services/audit_middleware` |

## EVICTED (coincidence — do not re-shelve)

| primitive | reason |
|---|---|
| `canonhash` | `version.py` and `dirtrust` both hash, but canonicalize **differently** (file vs. dir). The shared core is just `hashlib`; the value is the per-use canonicalization, which diverges. Unifying would abstract the trivial part and fight the valuable part. |

---

*The `canonhash` eviction earned the shelf its keep on day one: writing down both sightings is exactly
what exposed that the common part is trivial and the valuable part diverges.*
