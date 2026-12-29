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

**This ledger only works if it is read.** The 2026-09-13 substrate audit
(`docs/design/substrate-audit-2026-09.md`) found `slugify` at **four** independent
implementations, none of them recorded here — the rule of three fired twice over and nothing
caught it, because nobody consulted the file the convention tells them to consult. That is the
ledger's own failure mode, written down so the next reader sees it. (Consolidated the same day
into `core/vault/slug`; the duplication also *hid a defect* — see that module's docstring — which is
the argument for the rule that is not about tidiness.)

---

## PROMOTED (extracted, shipped)

Extracted to one place and consumed from there. Most are shelf packages, pinned by git tag in
`backend/pyproject.toml` and imported like any other dependency; `slugify` is the exception — it is a
**local** extraction. The `import` column says which is which: a bare package name is on the
shelf, `a2kay.core.*` is here.

The reason `slugify` stays local is **build-vs-adopt, not ownership**. This file said until
2026-09-13 that it encodes "a2kay's own filename convention" — that does not survive shelf
resolution 0010, which says define a capability generically and let the consumer *weight* it,
never *scope* it. After the extraction the a2kay-specific part is two default values
(`max_length=48`, `fallback="untitled"`), and both are already parameters; nothing a2kay-shaped
remains in the function body. The argument that holds is simpler: **`python-slugify` already
owns this capability**, so a shelf package would be a worse version of a dependency anyone can
take. What *is* worth carrying to a second project is the licence finding — `anyascii` is ISC
and dependency-free where `python-slugify`'s transliterator is Artistic/GPL-dual, which is the
wrong fit under Apache-2.0.

| primitive | import | stop caring about | call sites |
|---|---|---|---|
| `atomic-write` | `from atomic_io import atomic_write_text` | partial writes / crash-torn files (tempfile → fsync → `os.replace`) | `core/files/frontmatter_io.py:write` · `services/ontology_store.py:_persist` |
| `sqlite-sidecar` | `import sqlite_sidecar` | the SQLite sidecar dance (mkdir parent · `":memory:"` passthrough · autocommit + explicit `BEGIN IMMEDIATE` · WAL · extension load) and what was learned, not read: busy is not corruption, an integrity check needs a fresh connection, `-wal`/`-shm` travel with the file, a time column is fixed-width text | `services/graph_store.py:open` · `services/search/index/conn.py:connect` · `services/jobs/history.py:open` · `services/derived_store.py:set_aside` · `services/indexes.py:_rebuilt_on_drift` · `app.py` |
| `managed-region` | `from managed_region import replace_region` | idempotent, prose-preserving machine-owned block between markers (direnv/terraform pattern) | `services/projection.py:replace_region` |
| `slugify` (local) | `from a2kay.core.vault.slug import slugify` | four copies of one filename convention — the length cap and the empty-input fallback are parameters, not forks | `a2kay_migrations/knowledge/bibliography.py` · `services/feedback_store.py` · `bootstrap/jobs/adopt_inbox.py` · `services/migration/manifest.py` |
| `derived-path` (local) | `from a2kay.core.vault.vault_paths import is_derived, is_indexable` | "is this path machine-written?" — the predicate behind the indexer skip, the event-free rule and the sync exclusion | `services/graph_indexer.py` · `services/reconciler.py` · `services/watcher.py` · `services/discovery.py` · `routers/entity.py` · `core/vault/layout.py` |
| `yaml-merge` | `from yaml_merge import merge_into` | writing a model back into a YAML document without deleting its author's comments | `services/ontology_store.py` · `services/history/sync/snapshots.py:dump` (through `Document.with_frontmatter`) |
| `mcp-envelope-reader` | `from a2effect.testing import envelope_of` | the error envelope out of an MCP result (structured content or its first text block), and the step `the call is refused with "{code}"` (`a2effect.testing.steps`) | `backend/tests/usecases/conftest.py:Agent` (owner, 2026-10-10: Gherkin steps move to the shelf; ADR 0047 amended) |
| `mcp-steps` | `from mcp_steps import McpSessions` | one MCP session per actor on one server, called synchronously, the last result or refusal kept; the step `{actor} calls "{tool}" with:` | `backend/tests/usecases/conftest.py:Agent` |
| `json-match` | `from json_match import dig, compare, matches` | dotted paths, text comparison and subset match for a step's `Then` | `backend/tests/usecases/steps/assertions.py` |
| `bdd-tags` | pytest plugin (installed = on) | `@spec:`/`@bug:` traceability, `@known_bug:` strict xfail, `@pending` skip | every `backend/tests/usecases` feature |
| `temp-git-repo` (part) | `from git_porcelain.testing import apply_hermetic_env, git` | git that reads only what the test gives it, and a runner that fails with git's stderr | `backend/tests/conftest.py:_hermetic_env` · `backend/tests/usecases/conftest.py` · `backend/tests/usecases/steps/{history,owner}.py` (the unit tests' own `_git` copies are not moved yet) |
| `fake-launchctl` | `from launchd_agent.testing import FakeLaunchctl, RefusingLaunchctl, refusing_launchctl_bin` | a `launchctl` that records, refuses, or refuses from `PATH` | `backend/tests/conftest.py:_refusing_bin` · `backend/tests/owner/test_owner_login_item.py` |
| `hermetic-llm-env` | `from any_llm.testing import hermetic_llm_env` | the machine's LLM providers leaking into a test | `backend/tests/conftest.py:_hermetic_env` |
| `fake-embedder` | `from anyembed.testing import hash_vector` | a unit vector that depends only on its text, no model loaded | `backend/tests/conftest.py:_fake_vector` |

`atomic-write` was **born now** (bug ① — `ontology_store._persist` truncated a type definition on a
mid-write crash) and has since reached 2 confirmed sites. `duckdb-sidecar` was promoted from the
design's "thin helper" slot with 4 confirmed call sites (the four sidecar stores' `open`), and
**evolved rather than siblinged** on 2026-09-18 (shelf resolution 0007) when the substrate audit
found four DuckDB findings sitting in a2kay comments — every one learned from a failure rather than
from the documentation, which is resolution 0012's promotion trigger. Two had a code shape and left:
`is_lock_conflict` (a2kay was string-matching a vendor message privately, so a reworded one would
have broken it in silence) and `rename_column`. Two did not and stayed as README rules, because they
belong to a writer the package does not have — the ART-index corruption under upsert churn, with its
counterintuitive negative twin that adding a secondary index to a small table makes it no faster
*and* corruptible; and the static FTS index whose rebuild is O(corpus) and whose stale flag must be a
row in the file rather than instance state. Recorded here because the next audit will re-find the
comments at `graph_indexer.py:267` and `search/index.py:105` and should know they were already
promoted, as knowledge.

**`duckdb-sidecar` retired 2026-10-05 (sqlite-graph-and-logs).** Every store moved to SQLite, so a2kay no longer depends on it; its row above became `sqlite-sidecar`, the same dance for SQLite with three consumers (two derived indexes that set aside and rebuild, one log that never does — run history; the audit log became JSON lines in lean-logs). The one-owner rule it used to imply is now `core/vault/owner_lock.py` — an explicit re-entrant `flock`, the first sighting of a `process-lock` primitive (WATCH below).

| `any-markdown` | `from any_markdown import Markdown, anchor_of, parse_one` | where markdown hides its code — reading a `[[wikilink]]` that is really a syntax example, and rewriting one inside backticks | `services/graph_indexer.py` (edge extraction) · `services/validation/service.py:_iter_wikilinks` (gate + report) · `services/graph_edge_rules.py:wikilink_anchor` · `services/link_names.py:_resync_body` (the write path) |

`any-markdown` retired `core/links.py` on 2026-09-18, under the shelf's resolution 0015 — an
ergonomics gap is a promotion trigger. Nothing here was broken and no library was fought: wikilinks
are not CommonMark, so none extracts them, and a2kay hand-rolled the block scan around them and
handed `re.Match` objects to five call sites. The package found two silent defects in that scan
(a four-space indented code block was never skipped; a short closing fence closed a longer one) and
established that the naive repair is worse than the bug, because "four spaces means code" breaks
indented list continuations, which carry real links — this vault has three. The block grammar is
now markdown-it-py's.

`canonical_id` did **not** go with it. That numeric ids are padding-insensitive is a2kay's identity
rule (the 2026-07-04 decision, ADR 0030), so it moved to `core/uri.py` beside the scheme it serves —
which also retired the deferred import and `# avoid a module-level cycle` noqa in `routers/graph.py`.
Recorded because the next audit will see `wikilink_anchor` still in `graph_edge_rules.py` and should
know it is a2kay's own two-line helper over `parse_one`, not a missed extraction.

| `async-scope` (`[asgi]`) | `from async_scope.asgi import serve_asgi` | serving an ASGI app on a loopback port and having it actually close — three failures a2kay had learned and kept as comments, one of which it had never fixed | `mcp_endpoint.serve_mcp` (which is now the path and the client, nothing else) |

`async-scope` retired `net_transport.py` on 2026-09-18. The audit had listed that file as a package
of its own and that was wrong on both counts: what generalizes in it is not TCP transport but what
happens when a server refuses to shut down, and `async-scope` was already the package about a scope
closing cleanly. Two of the three lessons were a2kay's, dated and paid for — the sse-starlette global
nothing resets, and the graceful drain that never finishes. The third was found *during* the
extraction and had been live here since the file was written: uvicorn reports a failed lifespan as
`SystemExit`, which asyncio re-raises into the event loop, so the caller's `except` never runs and it
sees a `CancelledError` with the real cause only in the log. The extraction also corrected a belief
this repo held — `force_exit` does not get `serve()` to return while a handler holds an open
response, so every such teardown had been paying the full five-second timeout.

**The rest of the shelf a2kay already consumes**, which this table used to omit while claiming to be
the complete "left a2kay" set: `page-tsv`, `git-porcelain`, `any-llm`, `anyembed`, `convert-md`,
`llm-wobble`, `lean-wire`, `a2effect`. They arrived by adoption rather than promotion, which is why
they were never listed — but a reader asking "what does a2kay no longer own?" needs them here.

**`a2effect` 0.2.0 — evolved, not wrapped (error-catalogue, 2026-10-05).** The error `code` (a
class attribute checked at definition like `kind`), envelope v2 (`{code, message, hint, retryable,
details, envelope_version: "2"}`) and `codes(root)` (a hierarchy's code table, refusing a
duplicate) went into the shelf package rather than an a2kay reshaper over the v1 envelope: two
envelope shapes in one process, one owned by nobody, and a `code` rule that could not be enforced
at class definition without reaching into the base. a2kay's catalogue test and the job spoke's
rehydration both read `codes(A2KayError)`.

This section said, until 2026-09-12, that the first three "ride inline in `a2kay.core`" and
"graduate to `packages/` only on a real second consumer". Both halves were wrong: they had already
graduated, and the second-consumer rule is not the shelf's — Article VII promotes in the moment,
with no second consumer required. The rule of three above governs extraction **inside a2kay**; it is
not the bar for reaching the shelf.

## PROMOTE-REVIEW (count ≥ 3 — extract next)

| primitive | count | stop caring about | call sites |
|---|---|---|---|
| `frontmatter-coerce` | 5 | a malformed frontmatter value taking down a whole-vault walk — it is dropped, never raised | `services/graph_indexer.py:_identity_keys` (×2) · `graph_indexer.index_vault` · `services/search/index/` (×2) |

`frontmatter-coerce` sits here, **not** in PROMOTED where this file used to list it: it still lives
at `a2kay.core.schema.coerce` and has never left the repo.

**Not promoted, decided 2026-09-24 (a2kay-vli).** The proposed home was an EVOLVE of `lean-wire`,
on the grounds that `opt_str` is built on its `is_empty`. Two reasons against:

- `lean-wire`'s capability is *agent-facing wire payloads* — what a model reads. `opt_str` reads
  untrusted frontmatter. Resolution 0008's test (read the name cold, does it say what you get)
  fails: nobody looks in `lean-wire` for a total YAML-value reader. Sharing `is_empty` already keeps
  the two notions of absence identical, since `opt_str` imports it; co-location adds nothing.
- The two "further sightings" this file listed were not sightings. `services/jobs/manifest.py`'s
  `_as_text_sequence` differs on purpose (a bare scalar is a one-item sequence: `triggers:
  "note.created"` is one trigger), as `coerce.py`'s own docstring says. `_as_optional_text` did
  differ by accident — it kept `""` as a value — and now calls `opt_str`. Real count: 1 module,
  5 call sites, 1 consumer.

## SHELVED (count = 2 — watched, not extracted)

| primitive | stop caring about | call sites | note |
|---|---|---|---|
| `eventlog` | an append-only log of JSON payloads | `services/audit_store.py` · `services/jobs/history` | since lean-logs they share nothing: the audit log is rotated JSON lines, run history a SQLite table queried by job name. Two shapes, so nothing to extract |
| `clock` | an injectable "now" so a test need not freeze the world | `services/jobs/scheduler.py:42` (a function) · `services/feedback_store.py:103` (a default-arg lambda) | two spellings of one thing |
| `keyset-cursor` | mint/read an opaque page cursor and decide whether a next page exists | `routers/entity.py:list_` · `routers/graph.py:query` | **extracted locally to `core/cursor.py`** — was two `int(cursor)` calls on caller text (a malformed cursor was a 500) over two OFFSET cursors that shifted under any interleaved write. Still count 2, so it stays here rather than going to the shelf; the duplication is gone either way |
| `thread-join-on-cancel` | a cancelled `asyncio.to_thread` leaves its thread running past the lock release or store close that follows | `services/retrieval.py:ensure_search` · `routers/search.py:search` · `services/search_warm.py:embed_batch` | **promoted** to the shelf as `async_scope.to_thread_joined` (async-scope v0.3.0, an evolve); `core/off_loop.py` is gone |
| `monotonic-stopwatch` | `time.monotonic()` start/stop → elapsed ms | `services/jobs/runner.py:177` · `core/audit_middleware.py` · `services/evidence_verification_service.py:172` | at 3, but `time.perf_counter` is the whole primitive |

## WATCH (count = 1 — one sighting, noted so the 2nd is recognized)

| primitive | stop caring about | site |
|---|---|---|
| `rank-fusion` | reciprocal rank fusion (k=60) | `services/search/query.py` |
| `git-blob-batch` | binary-safe cached blob reads through one owned `git cat-file --batch` child, closed on success and failure | `services/git_blobs.py`; shelf candidate for `git-porcelain`, kept local by the sync performance task's explicit instruction; the metadata-only tree merge in `services/history/sync/trees.py` is the matching capability gap |
| `process-lock` | an exclusive, non-blocking, kernel-released file lock, re-entrant within a process and not inherited by children | `core/vault/owner_lock.py` |
| `log-denoise` | drop exactly one benign third-party ERROR record, pass everything else | `serve.py` (the second site, `net_transport.py`, was retired) |
| `procrun` | subprocess + timeout + rlimit + sentinel-marked stdout | **promoted** to the shelf as `any_proc.run` (any-proc v0.1.0); `services/jobs/runner.py` keeps trust, history and the job argv |
| `redact` | payload field redaction | `services/audit_middleware` |
| `settle` | mtime quiescence — "the file is still being written" | `bootstrap/jobs/adopt_inbox.py:111` (a second, independent debounce from `watcher.py`'s) |
| `restart-budget` | capped backoff + a rolling failure window (systemd's `StartLimitBurst`) | **promoted** with the whole supervisor as `any_proc.supervise` (any-proc v0.1.0); `owner/daemon.py` keeps the serve policy |
| `temp-git-repo` | a throwaway git repo, optionally with a bare remote wired up (test-side) | `backend/tests/services/test_sync.py:22,33` + 4 more, byte-identical |
| `scripted-callable` | a fake clock / scripted probe that yields queued values then repeats the last (test-side) | `backend/tests/owner/test_owner_daemon.py:49,64` |

## EVICTED (coincidence, or the library already did it — do not re-shelve)

| primitive | reason |
|---|---|
| `derived-path` | **Not evicted — done.** Extracted locally to `core/vault/vault_paths.py` (74bbde2, 2026-09-21) and listed under PROMOTED. Kept here one cycle so a reader of an older copy of this file finds where the PROMOTE-REVIEW row went. |
| `capture-run` | **One line is the whole primitive.** `subprocess.run(cmd, capture_output=True, text=True, check=False)` at `__main__.py`, `owner/login_item.py`, `menubar/app.py`. A helper would save no line and add an import — resolution 0015's risk #1. Same verdict as `monotonic-stopwatch`. |
| `lazy` | **The prescribed deletion does not fit (checked 2026-09-24).** Of the three sites, `search/embed.py` is no longer lazy and `spoke_client._ensure` is a bounded retry across fresh event loops, not an init. The last, `owner/daemon.py:_layout`, seeds its cache from a constructor argument so a test can inject a layout; `functools.cached_property` has no seed, and forcing one means writing `__dict__` by hand. |
| `truncate` | **The prescribed deletion would change behaviour (checked 2026-09-24).** `discovery._truncate` keeps newlines on purpose — it cuts markdown prose that a model reads — and `textwrap.shorten` collapses them. `search/query._snippet` does collapse, but `shorten` returns only its placeholder when the first word is longer than the width, so a note opening with a long URL would get an empty snippet. The two sites answer different questions, and `[:width]` is the whole of the one they share. |
| `canonhash` | `version.py` and `dirtrust` both hash, but canonicalize **differently** (file vs. dir). The shared core is just `hashlib`; the value is the per-use canonicalization, which diverges. Unifying would abstract the trivial part and fight the valuable part. |
| `schema-builder` | **The 67 `EntityType(...)` literals across 13 test modules are test *data*, not scaffolding.** The 2026-09-13 audit proposed an `a_project(**overrides)` builder; checking the sites refuted it. The four `_schemas()` helpers are nested subsets, not copies — `test_id_authority` omits relations *because* it is about ids, `test_search_index` sets `supports_statements=True` *because* it is about statements, `test_reconciler` declares one kind *because* that is its whole world. The three `_project()` helpers differ on exactly the axis their test asserts. Only one literal repeats byte-for-byte (`EntityType(name="note", file_pattern="Notes/{slug}.md")`, 6×) and even that must stay: `routers/test_composition_validation.py:135-141` asserts the *contrast* between it and a `shape="leaf"` twin, so naming one half would hide the difference under test. A builder with defaults would either carry the union — wrong for every caller — or need so many overrides that each site says what the literal already says. |
| `findings-policy` | **Neither adoptable nor promotable — measured 2026-09-19, after Alex asked whether a2kay had accidentally invented a validation framework.** It had not. Value validation is `jsonschema` (`validation.py:444` compiles the authored `fields` into a `Draft202012Validator` with a format checker) and the schema definition is pydantic. What *is* ours is the layer deciding what to do about a finding: `DEFAULT_SEVERITY`, `ALWAYS_BLOCK`, `GATE_BLOCK`, per-type `validation_overrides`, and the ratchet baseline. **ADOPT refused on evidence:** `mypy-baseline` 0.7.4 is welded to mypy's stdout — `Error.new()` builds only from a mypy output line by regex, the baseline is a list of *cleaned text lines* matched by exact `list.remove()`, the filter is a `Command` reading stdin and returning an exit code, `Error` is private, and the public API is a CLI. There is no `(subject, check)` primitive to reuse, and a2kay's baseline is deliberately coarser — `(path, check)` pairs with no line number, which is what survives an edit. `betterer` is npm-only, not on PyPI. **PROMOTE refused on size:** comments and the check table stripped, the whole layer is ~25 lines of logic — `_severity_for` is 4 (always-block, per-subject override, default), `write_baseline` is 4, `_baseline` is 3, `gate()` about 8. The 57-line severity block is almost entirely the *argument* for why each check is warn, which is a2kay's domain knowledge and cannot travel. Resolution 0015's own risk #1 names this exactly: a delegation that saves one line is not DEEP. Recorded so the next audit does not re-propose it. |
| `json-coerce` | **pydantic already ships it.** `pydantic_core.to_json` / `to_jsonable_python` handles `Path`, `datetime`, `UUID`, `Decimal`, `set`, `Enum` and dataclasses correctly, where `core/json_util.py:json_fallback` turns a `set` into the string `"{1, 2}"`. Evicted rather than promoted: AGENTS.md §2 says a model is a codec and the helper must not exist. `services/validation.py:352` looks like a third sighting and is **not** — it normalizes ruamel-parsed dates *before validation*, a different question, and folding them would repeat the `canonhash` mistake. |

---

*The `canonhash` eviction earned the shelf its keep on day one: writing down both sightings is exactly
what exposed that the common part is trivial and the valuable part diverges. The `slugify` omission,
found 2026-09-13, is the counter-lesson: a ledger nobody reads catches nothing.*
