# Substrate audit — a2kay vs. the shelf (2026-09-13)

A pedantic pass over every module in `src/a2kay/`, asking one question per module: **is this
a2kay's product, or is it substrate a2kay should have stopped caring about?**

Method: the `codebase-design` vocabulary — **module**, **interface**, **depth**, **seam**,
**leverage**, **locality** — and its **deletion test**: *imagine deleting this module. If
complexity vanishes, it was a pass-through. If complexity reappears across N callers, it was
earning its keep.* Domain terms follow `docs/glossary.md`; the shelf's rules are cited by
resolution number from `<shelf>/docs/resolutions/`.

Six sweeps ran: the shelf's 29 packages and its `PROMOTE` mechanics; `core/` plus the ten
top-level modules; `services/` + `routers/` + `cli/` + `bootstrap/` + `menubar/`; then three
creative passes — capability archaeology against the 53 specs, the test suite, and a
sharp-edge hunt through comments and commit bodies.

---

## The headline, stated honestly

Extracting **every** genuine piece of substrate removes roughly **1,800–2,200 LOC of `src/`
— about 11–13% of 17,087.** The remaining ~87% is genuinely a2kay's product: the ontology
engine, the graph projection, the validation ratchet, the sixty-odd wire models. **Substrate
extraction is not the lever for a materially smaller a2kay.** That would be a conversation
about deleting features, not relocating them. This document says so rather than inflating
the candidate list to reach a better-sounding number.

**The lever is somewhere else.** `tests/conftest.py` is three lines and defines zero fixtures,
across 171 files and 20,604 LOC — 45 byte-identical copies of one vault scaffold, 28 copies of
a one-line `asyncio.run` wrapper, 67 inline schema literals. Six fixtures that do not exist
would delete **~700–800 LOC** with no shelf work at all. See § The test suite.

Net across both: roughly **2,500–3,000 LOC**, and the cheaper half needs no tag, no worktree
and no coordination with the shelf.

The most valuable findings are not "move code to the shelf" at all.

### 1. `core/surface.py` is dead code

38 LOC. `grep` finds **zero production importers** — the only file that imports
`detect_surface` is `tests/services/files/test_reconciler.py:8`, which tests it directly. Its own
docstring concedes the premise:

> *"The transport/client id is not yet threaded onto the per-call context, so v0.1 records
> `unknown` whenever that hint is absent."*

Nothing threads a hint, so the function returns `UNKNOWN` unconditionally in production. It
is a `dict.get(k, k)` waiting for a caller that was never written. **Delete it, and the four
tests with it.**

### 2. `slugify` exists four times and is on neither shelf

| site | core | fallback | trim order |
|---|---|---|---|
| `services/bibliography.py:104` | `re.sub(r"[^a-z0-9]+", "-", text.lower())` | `"untitled"` | `.strip("-")` → truncate → `.rstrip("-")` → `or` → `.strip("-")` |
| `services/feedback_store.py:89` | *identical regex* | `"feedback"` | `.strip("-")` → truncate → `.rstrip("-")` → `or` |
| `bootstrap/jobs/adopt_inbox.py:68` | *identical regex* | `"file"` | `.strip("-")` → truncate → `.strip("-")` → `or` |
| `services/migration/manifest.py:33` | `[^A-Za-z0-9]+` then `.lower()` | sha256[:8] | truncate at 60, then hash-suffix |

Four sightings, one shared core, and the **only** real divergence is the fallback string —
which is a parameter, not a reason to fork. The rule of three (`docs/design/primitive-shelf.md`)
fired twice over and nobody noticed, because the ledger was never consulted.

**Resolved 2026-09-13, same day, into `core/vault/slug.py`** — and consolidating exposed a defect the
audit had not looked for: `re.sub(r"[^a-z0-9]+", ...)` over `Проект` or `報告書` leaves *nothing*, so
every non-Latin title collapsed onto the same fallback slug. In a vault whose author writes in
more than one script, that is a live collision. The fix transliterates first via `anyascii`
(ISC-licensed, dependency-free, and the identity function on ASCII, so slugs already on disk
render byte for byte the same — verified over 20,000 random ASCII inputs); `python-slugify`'s
transliterator is Artistic/GPL-dual, which is the wrong fit under Apache-2.0.

**The generalizable lesson is the licence finding, not the code.** It stays local — but the
rationale recorded in the ledger ("a2kay's own filename convention") does not survive shelf
resolution 0010, which says define a capability generically and let the consumer *weight* it,
never *scope* it. After the refactor the a2kay-specific part is two default values, both
already parameters. The argument that holds is build-vs-adopt: `python-slugify` already owns
this capability, so a shelf package would be a worse version of an available dependency.

### 3. The repo violates its own "one notion of absence" rule in seven places

`AGENTS.md` §2 names this as a code rule no linter enforces, and `core/schema/coerce.py:21` spells
out the defect in its own docstring:

> *"The local spelling was `value in (None, "")`, which is an equality against literals — and
> equality is exactly what lean-wire's own docstring records going wrong elsewhere."*

`lean_wire.is_empty` is a declared dependency. **Two** sites use it
(`core/schema/coerce.py:42`, `services/feedback_store.py:81`). **Seven** still use the literal
spelling — and they do not even agree with each other:

- `services/graph_indexer.py:126,165,198,476` — `in (None, "")`, so `[]` reads as **present**
- `services/validation.py:348` — `in (None, "", [], {})`, so `[]` reads as **absent**
- `services/migration/manifest.py:120` — `in (None, "")`
- `services/migration/provenance.py:35` — `in (None, "")`

Two notions of absence in one codebase is exactly the bug class that put an empty string into
a relation target (`services/migration/writer.py`, per AGENTS.md). This is a correctness
ticket, not a style one.

---

## Verdicts

### PROMOTE — generic, deep enough, nothing on the shelf covers it

**`core/files/frontmatter_io.py`** — 97 LOC, zero a2kay knowledge. The cleanest seam in the repo.

Capability: *round-trip-preserving frontmatter read/write*. The obvious package,
`python-frontmatter`, defaults to a PyYAML handler that **destroys comments and key order**.
The module's own comment records that copying ruamel's `CommentedMap` into a plain `dict`
silently deleted users' comments. A library exists; it fails the bar; this is ours.
Atomicity is already correctly delegated to `atomic_io.atomic_write_text`.

**`core/version.py::write_with_precondition` + `conflict_path`** — ~70 of 166 LOC.

Capability: *compare-and-swap over a file* — hash, CAS, bounded retry re-merging against the
fresh base, park the loser beside the winner. **This is the one unambiguous "nothing does this
and it is a shame."** `os.replace` gives atomicity. `fcntl.flock` gives pessimistic locking.
`filelock` — the popular package — solves mutual exclusion, which is the *other* problem.
PyPI has CAS for S3 ETags and etcd and **nothing for local files.**

*Pedantic findings inside it:* the happy path calls `compute_version` three times (lines
133–134) plus a full re-read and re-parse of the file it just wrote — four SHA-256 passes and
two YAML parses per guarded write. `_canonical_frontmatter` uses `json.dumps(default=str)`, so
the version hash depends on `str()` of a ruamel scalar type. `conflict_path` does
`when_iso.replace(":", "-")` after the fact where `strftime("%Y%m%dT%H%M%SZ")` produces a
filesystem-safe stamp directly.

**`core/files/file_pattern.py`** (minus `identify_type`) — ~120 of 168 LOC.

Capability: *bidirectional path templates*. Python has `str.format` forward and **nothing** in
reverse. **Evaluate PyPI `parse` first** — it is literally "the inverse of `format()`",
well-maintained, depended on by pytest-bdd and behave, and offers `parse.compile()` for
caching. Three custom converters would be needed: the lazy `[^/]+?` capture (so `{id}-{slug}`
splits at the *first* hyphen), the `*_path` suffix meaning "may span `/`", and `IGNORECASE`.
Prior art worth reading either way: `werkzeug.routing.Rule` and Starlette's `compile_path`
solve the identical problem with converters.

*Pedantic finding:* `_to_regex` rebuilds the pattern string and calls `re.compile` on **every**
`reverse_match`. `identify_type` calls it once per registered schema per file, so vault
indexing is O(files × types) regex constructions. `re`'s 512-entry internal cache saves the
compile but not the string building. One-line `functools.lru_cache` fix.

**`net_transport.py`** — ~95 of 130 LOC. The only a2kay content in the file is
`MCP_PATH = "/mcp/"`.

Capability: *run an ASGI app on an ephemeral loopback port for the duration of a block*.
Uvicorn has **no await-until-started API**; `while not server.started: await asyncio.sleep(0.02)`
is the community workaround, and that is uvicorn's fault, not a2kay's. Two hard-won bits are
precisely why this belongs in a library where they get fixed once:

1. Resetting `sse_starlette.sse.AppStatus.should_exit` — a third-party process global poisoned
   by the *previous* server, breaking the next one in the same process.
2. `force_exit = True` + `asyncio.wait_for(task, 5.0)`, because graceful shutdown waits forever
   on an open Streamable-HTTP stream.

**`owner_login_item.py`** — ~130 of 191 LOC. a2kay content is `_BUNDLE_LABEL`, the
`program_arguments`, and a log path.

Capability: *manage a macOS user LaunchAgent as a testable, injectable unit*. `plistlib.dumps`
is the right API and is used. **Nothing on PyPI is worth adopting and that is a shame** — the
`launchd` package is stale; `supervisor` and `python-daemon` target the wrong layer. The
extractable value is what a naive version would not have: the injected `run_launchctl` runner
(unit-testable against a temp `agents_dir`, never touching real launchd), the failed-install
**rollback** (`plist_path.unlink` on a non-zero `bootstrap`, so `status` cannot report
installed-but-not-loaded forever), and the `_resolve_uv` knowledge that launchd runs with a
minimal PATH so a bare command name fails.

**`owner_daemon.py` supervisor** — ~200 of 379 LOC.

Capability: *supervised child — spawn, health-probe, capped exponential backoff, rolling
restart budget, graceful-then-forceful stop*. This is systemd's `StartLimitIntervalSec` /
`StartLimitBurst` and launchd's throttling, reimplemented. Every effect is already injected
(`spawn` / `probe` / `sleep` / `clock`), which is exactly what makes it extractable. The only
a2kay content is a 15-line `"ownerconflict"` exit sniff (`:298-312`).

*Related:* `_rotate_log` (`:55-70`, 16 LOC) reimplements `logging.handlers.RotatingFileHandler`
with `backupCount=2` — but **justifiably**, because the child writes via `stdout=` not a
logger, which a handler cannot intercept. Worth a comment saying so, so the next reader does
not "fix" it.

**`services/jobs/trust.py`** — 74 LOC.

Capability: *direnv-style trust-this-directory-on-this-machine, invalidated by content hash*.
Reinvented everywhere — direnv, VS Code workspace trust, `git config safe.directory` — and
packaged nowhere.

**`services/search/chunk.py`** — 58 LOC, zero dependencies.

Capability: *heading-aware overlapping markdown chunking*. The alternatives are langchain's
`MarkdownHeaderTextSplitter` or llama-index: a multi-hundred-megabyte dependency for 58 lines.
**Extraction also fixes a real bug:** the line number of each chunk is computed as
`full_text.count("\n", 0, abs_start)` — an O(n) scan per chunk, so **O(n²) per document**.

**`services/jobs/schedule.py`** — 116 LOC.

Capability: *one schedule spec — interval or cron — plus a due check*. `timedelta` cannot parse
`"15m"`. Pydantic parses ISO-8601 `PT15M`, a spelling no human writes in a config file.
`croniter` answers "next fire" but not "is this due given a last run". **BENCH against
APScheduler before promoting** — its `IntervalTrigger` / `CronTrigger` plus
`get_next_fire_time(prev, now)` is this module's exact API including the never-run case, and
the shelf's doctrine is explicit that a contract's tests are a standing tender a dependency may
win.

*Delete the internal dead weight first:* `is_valid_cron` is defined, exported, tested — and
**never called by production code**. Safe to remove: no `__all__` consumer, tests-only.

**Correction, 2026-09-13.** This paragraph previously said `is_cron_like` hand-rolls the
heuristic `croniter.is_valid` would have answered. That is wrong, and `is_cron_like` must be left
alone. The two answer different questions: `is_cron_like` returns True for *invalid* cron **on
purpose**, so `schedule_is_due` routes to `cron_is_due`, which logs the parse failure instead of
silently treating a typo as "no schedule at all".

**`services/jobs/runner.py::_rlimit_preexec`** — 30 LOC.

Capability: *POSIX resource-limited child spawn*. `resource.setrlimit` is the primitive; the
transferable knowledge is the recipe — clamp to the inherited hard cap, swallow macOS's
refusals. Mildly urgent: `preexec_fn` is deprecated and thread-unsafe, and Python 3.11's
`process_group=` does not cover rlimits, so a `posix_spawn`-based primitive would earn its keep.

**`spoke_auth.py` + `server_token.py`** — ~110 LOC collapsing to ~60. **Merge first, extract
second.**

These are near-duplicates: the same `"X-A2kay-Token"` header literal declared **twice**, in two
modules, each with its own `# noqa: S105`; the same `_HEADER_BYTES`; structurally identical
`__call__`; byte-identical `_deny` but for the message string. They should be **one** middleware
taking `verify: Callable[[str], bool]` — the lease version passes `registry.resolve`, the static
version passes `partial(secrets.compare_digest, token)`.

*In the code's favour:* `path.touch(mode=0o600)` then `chmod(0o600)` then `write_text` looks
redundant and is not — `touch`'s mode is ignored when the file pre-exists, so the `chmod` is what
repairs a previously-wrong-perms file.

**The verb framework** — `routers/_base.py` (120) + `verb_derivation.py` (90) + `cli/verbs.py`
(205), ~415 LOC. **Largest extraction; deferred last.**

Capability: *declare a verb once, mount it on MCP + HTTP + CLI*. It is also the hottest area in
`git log` and the seam needs design work rather than a move. The genuinely good generic part is
the stamp-don't-wrap decorator technique — the decorators return the function **unchanged** so
`functools.wraps` chains and `@audited` / `@serialized_write` composition stay introspectable.
`cli/verbs.py` additionally reimplements ~40 LOC of what `typer` / `cyclopts` give free, plus a
two-phase `parse_known_args` trick that is a real, transferable answer to "a reflective CLI needs
its config before it can reflect."

### EVOLVE — the shelf already owns the capability

Resolution 0007's **monotonicity test**: expose more, remove nothing. Do the reconciliation in
the moment rather than growing a sibling and promising to merge later.

| a2kay code | target | why |
|---|---|---|
| `core/vault/owner_lock.py` (67) | **`a2effect`**, with the signature riding as a `duckdb-sidecar` feature | A textbook **sharp edge** (resolution 0012): DuckDB lock contention is detectable *only* by string-matching `"Conflicting lock is held"` inside an `IOException` — learned from a bug, not from the docs, which is precisely the lesson the shelf amortizes. But `a2effect.translate_to` is **already a dependency** and this function is a hand-rolled instance of it. The sizing rule then says the DuckDB-specific signature is a *feature of* a capability package, never a package of its own. |
| `core/schema/coerce.py` (`opt_str`, `str_seq`) | **`lean-wire`** | Already built on lean-wire's `is_empty`; the absence predicate and its total-coercion readers belong together. Nothing in the stdlib does this, and pydantic is the **opposite** posture — `TypeAdapter(str).validate_python` raises where this must miss. **And `services/jobs/manifest.py` reimplements both** (`_as_optional_text` ≡ `opt_str` at `:56-59`, `_as_text_sequence` ≡ `str_seq` at `:61-70`) while importing neither: sightings three and four of an already-promoted primitive. |
| ISO-instant formatting (~15 sites) | **`timefmt`** | a2kay spells one instant two ways. Four sites use `.isoformat()`, which emits `+00:00`. `routers/_entity_helpers.py:73` uses `datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")` — which exists *only* to force `Z` and silently drops sub-second precision. `timefmt` already owns the duration half of this capability; this is its instant half, plus the tolerant parse from `feedback_store.py:222-227`. **This, not a `datetime-extra`, is the honest home.** |
| `services/search/query.py::_rrf` (6) | a retrieval package, which does not exist yet | Already on the WATCH list as `rank-fusion`. Six lines and the famous `k=60`; `ranx` ships it. A feature, not a package — it may never clear the deep-module bar. |
| `mcp_resources.py` markdown tables (~20) | **`page-tsv`** | Hand-writes the `\| --- \| --- \|` separator **twice in one file**, while a2kay's own shelf tabular-response library is already a runtime dependency. |

### DELETE — the library already wrote it

| a2kay code | replace with |
|---|---|
| `core/json_util.py` (23), called from `services/audit_store.py:113` and `services/jobs/history.py:109` | **`pydantic_core.to_json` / `to_jsonable_python`** — native, in Rust, already dependency #2. Handles `Path`, `datetime`, `UUID`, `Decimal`, `set`, `Enum`, dataclasses. The hand-rolled `default=` turns a `set` into the string `"{1, 2}"` and a `Decimal` into a lossy `str`, and its `hasattr(value, "isoformat")` duck-check is the smell pydantic removes. AGENTS.md §2 already condemns it: *"a model is a codec… the helper must not exist."* |
| `core/surface.py` (38) + its four tests | **Nothing. It is dead.** See the headline. |
| `WriteGuard` the class (~25 of 86) | **`asyncio.Lock` is already an async context manager.** `__aenter__` / `__aexit__` delegate to `acquire()` / `release()` and return `Self` — `Lock`'s own behaviour verbatim. Keep `serialized_write` (genuinely absent from the stdlib; `contextlib.AsyncContextDecorator` binds one CM *instance*, not a per-`self` attribute), and spell the type as a `TypeAlias` or a subclass rather than a reimplementation. |
| `services/jobs/spoke_client.py:51,135` `_ALIAS` (2) | **`model_dump(by_alias=True)`.** The routers **already declare** those aliases 20+ times via `Field(alias="type")`. This dict is a second source of truth for the same mapping. |
| `serve_version.py::_LOCAL_RE` + `_commit_count` (~25) | **`packaging.version.Version`** — a universal transitive dependency that orders PEP 440 local segments numerically, correctly, without a regex. The `{version}+{distance}.g{sha}` format itself is exactly what `setuptools-scm` produces at build time, which would additionally fix the installed-wheel case this currently degrades on. |
| `services/jobs/spoke_client.py:62-78` major-version split | **`packaging.version.Version(a).major`** — one line, and correct for `1.0.0rc1` where `.split(".")` is not. |
| `core/schema/field_schema.py::_is_date_time` (8) | **Refuted, 2026-09-13 — keep the hand-written checker.** Two independent blockers. **Licence:** `jsonschema[format]` pulls **`rfc3987`, which is GPLv3**, into an Apache-2.0 project; the correct extra is `jsonschema[format-nongpl]`, and this repo has already rejected a dependency on exactly this basis (`pyproject.toml:23-25`, `anyascii` over `python-slugify`). **Behaviour:** `tests/core/schema/test_field_schema.py:62-70` asserts naive `"2026-04-27T10:00:00"` validates clean. RFC 3339 requires an offset, so it fails the `date-time` branch, and being a timestamp it fails the `date` branch too. Seven kernel ontology types declare `datetime` fields, so this reaches live vault data. The leniency is load-bearing, which the module docstring already said. |
| `services/search/query.py::_snippet` (2) | **`textwrap.shorten`** — test-clean, but it changes agent-visible search output for no functional gain. **`services/discovery.py::_truncate` must NOT be swapped** (corrected 2026-09-13): `shorten` collapses *all* whitespace including newlines, and `_truncate` runs over markdown prose — the copilot prompt, `me.md` profiles, context overlays — so every heading and list would be flattened. It also breaks `tests/services/discovery/test_discovery_service.py:54-60`, which asserts the `"truncated — call with detail=True"` marker that `shorten`'s `' [...]'` placeholder replaces. |
| `services/jobs/triggers.py::trigger_matches` (13) | **`fnmatch.fnmatchcase`** — passes all 15 existing tests, but **widens the grammar**: `?` and `[seq]` become live metacharacters, so a job author's typo silently becomes a wildcard on a surface that spawns subprocesses. Caveat, not a cleanup. |
| `services/jobs/scheduler.py:131-133,155-157` `_tasks` + `add_done_callback(discard)` | **`asyncio.TaskGroup`** (3.11+). The strong-reference-plus-discard dance is the documented workaround `TaskGroup` exists to delete. |
| `owner_daemon.py:316-321` | **`functools.cached_property`** — blocked, as it turns out: `_layout_cache` is *seeded from the constructor* for dependency injection (`tests/owner/test_owner_daemon.py:169-177` passes a layout in), and `cached_property` has no injection seam. Skip. `spoke_client.py:102-104` is a 3-attempt retry loop with an explicit `close()` invalidation, not a cache. **And `search/embed.py:24` was a factual error in this document** — `anyembed`'s `LocalEmbedder.__init__` is pure attribute assignment; the model loads lazily in `_ensure_model()`. Nothing is paid at import. |
| `services/ontology_store.py::default_config_root` | **`platformdirs.user_config_dir`** — already transitive. Note the hardcoded `~/.config` is *wrong on macOS* by platformdirs' convention (`~/Library/Application Support`); defensible for a dev tool, but it is a choice and should say so. |

### STAYS — domain, despite looking generic

`routers/responses.py` is the largest file at 688 LOC and is 60+ pydantic wire models — pure
product surface. `Page` already comes from the shelved `page-tsv`. **Deletion test: deleting it
concentrates nothing generic.**

Also domain: `core/schema.py` (the on-disk ontology format), `core/meta_schema.py`,
`core/typed_errors.py` (a vocabulary over the already-promoted `a2effect`), `core/uri.py`
(the `kay://` scheme *is* the addressing contract), `core/basis.py`, `core/inbox.py`,
`core/vault/layout.py`, `app.py`, `attach_recipe.py`, `verb_derivation.py`, `services/graph_*`,
`services/validation.py`, `services/sync.py`, `services/migration/`, `services/enrichers/`,
`bootstrap/jobs/*`, and `services/watcher.py` — whose debounce is `watchfiles`' own
(`debounce=1600`), correctly delegated, leaving only reconcile glue.

Two deliberate non-recommendations, since the temptation is real:

- **Do not adopt a DI container for `app.py`.** `dependency-injector`, `wireup` and `punq` all
  trade 80 lines of explicit, greppable constructor calls for a declarative graph you cannot
  read top to bottom. For six routers with fixed wiring, explicit wins.
- **Do not replace `core/uri.py`'s regex with `urllib.parse.urlsplit`.** It would hand back
  `.scheme` / `.netloc` / `.path` and still leave the slug charsets hand-validated, and its
  netloc handling of underscores is genuinely surprising. The single anchored regex is the
  better tool.

---

## The `*-extra` package

The shelf forbids this naming. `docs/resolutions/0008` says *"name a package for what it
delivers to any future consumer"*, and `agent-loop.md`'s sizing rule names `logging-extra` and
`httpx-utils` as **"resolution 0008's disease from the other direction."** Zero of the shelf's
29 packages are named after a dependency or a grab-bag.

The override is a deliberate amendment, not an oversight — see `<shelf>/docs/resolutions/0015`
(to be written). What it hosts, honestly:

| primitive | sightings | note |
|---|---|---|
| `slugify` | **4**, divergent | the headline finding; fallback string is a parameter |
| `capture-run` — `subprocess.run(capture_output=True, text=True, check=False)` | **3**, character-identical | `menubar/app.py:34`, `__main__.py:161`, `owner_login_item.py:110` |
| `clock` — injectable `now()` | **2**, two spellings | `services/jobs/scheduler.py:42` (a function) vs `services/feedback_store.py:103` (a default-arg lambda) |
| `offset-cursor` | **2**, divergent | `routers/entity.py:196,212` tests `len(matches)`; `routers/graph.py:181,196` tests a `has_more` flag. Both do `int(cursor)` on caller-supplied text, so a malformed cursor is a `ValueError` → 500 |
| `settle` — mtime quiescence ("the file is still being written") | 1 | `bootstrap/jobs/adopt_inbox.py:111`, a *second* independent debounce from `watcher.py`'s |
| `restart-budget` — rolling failure window | 1 | `owner_daemon.py:249-256`, 30 LOC — arguably deep enough to stand alone |
| `log-denoise` — drop exactly one benign third-party ERROR record | 2 | `serve.py:56-82`, `net_transport.py:69-80` — both are "someone else's library misbehaves in-process" |

**Proposed name: `stdlib-extra`** — it reads honestly cold as "things the standard library
should have", which is the one framing that satisfies 0008's actual test.

**Note what is *not* in it.** `datetime-extra` has no contents: `timefmt` already holds that
capability and resolution 0007 says evolve rather than sibling. `pydantic-extra` has no
contents either — **every** pydantic-shaped finding in this audit is a *deletion*, not a
promotion. And after the DELETE column runs, `lazy`, `truncate` and `monotonic-stopwatch`
evaporate into `cached_property`, `textwrap.shorten` and `perf_counter`.

---

## Bugs found in passing

Filed separately; listed here so the audit's cost is visible.

**Status 2026-09-24 (a2kay-z4c, a2kay-lp3).** 1-8 and 11 are fixed, each with a regression
test. Two got an answer the finding did not propose:

- **5 (strong references)** stays strong, deliberately. A weak bus would collect the ordinary
  spelling — `bus.subscribe(lambda e: ...)`, or a bound method of an object the caller does not
  otherwise keep — and silently stop delivering. Missed events with no error is the worse
  failure, and the one a caller cannot see. `blinker`'s `connected_to` was the half worth
  taking: `ChangeEventBus.subscribed` is that context manager, and both serve services use it.
- **11 (`BaseException`)** keeps the catch — it re-raises, and the `finally` must still record
  the outcome. Only the LABEL was wrong: a non-`Exception` now reads `cancelled:CancelledError`.

**9** is fixed too (`a2kay-atf`, 2026-09-24): the scheduler owns a bounded
`ThreadPoolExecutor` rather than counting against the default one, so the cap IS the pool
and covers both the schedule-poll and change-trigger paths. Two workers, because the cost
is memory — each child carries a 2 GiB `RLIMIT_AS` — and the old bound, the default pool's
`min(32, cpu + 4)`, is sized for waiting on IO. Jobs queue at the line rather than being
dropped. A second defect fell out with it: `asyncio.to_thread` hands out the default
executor's threads and the evidence backstop uses them, so a job burst could occupy every
one and stall the matcher.

Still open: **10** (`layout.py` bare `write_text`) as `a2kay-872`.

1. **`routers/admin.py:318`** — `datetime.fromisoformat(since)` **unguarded**. A malformed
   `since` escapes the verb as a raw `ValueError`. `services/feedback_store.py:222-227` already
   guards the identical parse and `admin.py` did not learn it. Same class as the `567297a`
   incident.
2. **`app.py::build_components`** — the lambda handed to `open_stores_or_conflict` returns a
   3-tuple, so a failure in the third `.open()` **leaks** the already-open `GraphStore` and
   `AuditStore` handles. `contextlib.ExitStack` is the stdlib answer.
3. **`jobsdk.py::_accepts_args`** counts `POSITIONAL_ONLY` / `POSITIONAL_OR_KEYWORD` only, so
   a job declaring `def run(ctx, *args)` has `wants_args = False` and its arguments are
   **silently dropped**. Add a `VAR_POSITIONAL` check. (This is the same defect class as the
   `ast.Assign`-only reader AGENTS.md §2 already records: *"a reader over source accepts every
   spelling the language allows."*)
4. **`core/writes/leases.py::resolve`** does a plain `dict.get` on a secret; `server_token.py` uses
   `secrets.compare_digest`. Same threat model, two answers.
5. **`core/events.py::ChangeEventBus`** holds subscribers by **strong** reference, so a
   forgotten unsubscribe pins a whole router graph for the process lifetime. `blinker` — the
   library Flask's signals are built on — holds receivers weakly by default and offers
   `signal.connected_to(receiver)`, which is this module's unsubscribe handle as a context
   manager. Worth reading even if not adopted. (The `tuple(self._subscribers)` snapshot during
   delivery is right, and blinker does the same.)
6. **`core/files/file_pattern.py::_to_regex`** recompiles per call → O(files × types) regex
   construction during vault indexing. One-line `functools.lru_cache`.
7. **`services/search/chunk.py`** line-number computation is O(n²) per document.
8. **`core/typed_errors.py`** annotates `kind` as `ClassVar[str]`, not `a2effect.ErrorKind`, so
   `kind = "polciy"` type-checks and fails at dispatch. `a2effect` exports the type.  <!-- codespell:ignore — the misspelling IS the example -->
9. **No global concurrency cap anywhere.** `services/jobs/scheduler.py::_schedule` suppresses
   overlap **per job name** only, so N distinct jobs start at once, each a 2 GiB-RLIMIT
   subprocess on the default thread pool.
10. **`core/vault/layout.py`** writes vault files with bare `Path.write_text` while
    `core/files/frontmatter_io.py` insists on `atomic_io` for the same vault. Low stakes — these run
    once, on absent files — but the two halves disagree about whether a torn write matters.
11. **`core/audit_middleware.py`** catches `BaseException`, so a `CancelledError` emits an audit
    row labelled `error:bug:CancelledError`. Deliberate or not, it needs a comment.

---

## Ledger drift

`docs/design/primitive-shelf.md` is materially wrong and has been corrected alongside this
audit:

- It listed `frontmatter-coerce` under **PROMOTED** while the import is still
  `from a2kay.core.schema.coerce import …`. It never left.
- Its PROMOTED table claimed to be the complete "left a2kay" set while `pyproject.toml` carries
  eight shelf packages it never named: `page-tsv`, `git-porcelain`, `anyllm`, `anyembed`,
  `convert-md`, `llm-wobble`, `lean-wire`, `yaml-merge`.
- `json-coerce` was recorded at two sightings when it had already been de-duplicated in-repo
  into `core/json_util.py`. It should be **evicted**, not promoted — pydantic covers it.
- `slugify` (4), `lazy` (3) and `capture-run` (3) were all past the rule of three and entirely
  absent.

One judgment call worth recording: `services/validation.py:352-363`
(`_normalize_for_jsonschema`) *looks* like a third `json-coerce`, but it answers a different
question — ruamel parses `date: 2026-04-27` into a Python `date` and validation must see the
on-disk ISO string. That is pre-validation normalization, not wire serialization. Folding them
together would abstract the trivial part and fight the valuable part — the same reasoning that
earned `canonhash` its eviction.

---

## Ranked execution order

**Tier 0 — free wins, no shelf involved.** Delete `core/surface.py`. Run the whole DELETE
table. Fix the absence-notion drift and the eleven bugs. Removes ~160 LOC and pays for itself
immediately.

**Tier 1 — clean seams, high depth.**
1. Shelf `resolution 0015` + the `agent-loop.md` sizing-rule amendment.
2. `core/files/frontmatter_io.py`.
3. `core/version.py::write_with_precondition`.
4. `services/search/chunk.py`.
5. `services/jobs/trust.py`.

**Tier 2 — real value, more seam work.**
6. `net_transport.py`.
7. `core/files/file_pattern.py`, after evaluating PyPI `parse`.
8. `spoke_auth` + `server_token` — merge first, extract second.
9. `services/jobs/schedule.py`, after BENCHing APScheduler.
10. `owner_login_item.py`, then the `owner_daemon.py` supervisor.
11. `stdlib-extra`, with whatever survives Tier 0.

**Tier 3 — deferred.**
12. `core/audit_middleware.py` (~150 LOC) — but evaluate OpenTelemetry first
    (`tracer.start_as_current_span` **is** latency + status + attributes, and `_result_label`
    **is** `span.set_status`), and `wrapt`, which would delete the duplicated ~50-LOC
    sync/async wrapper pair.
13. The verb framework — largest extraction, hottest file in `git log`, needs design.

---

# Creative pass — three lenses the mechanical sweep missed

The sweeps above asked *"which plumbing is generic?"*. These three ask different questions, and
two of them found more than the original audit did.

## Lens 1 — the test suite

**`tests/conftest.py` is three lines and defines zero fixtures.**

```python
"""Shared pytest fixtures."""

from __future__ import annotations
```

That is the entire file, against 171 test files, 20,604 LOC and 1,152 tests. Every piece of
scaffolding in the suite is a module-private `_helper()` copy-pasted between files. **The 1.2:1
test-to-source ratio is not thoroughness, it is duplication.**

| duplicated scaffold | copies | recoverable |
|---|---|---|
| the 8-line `VaultLayout.resolve` → `scaffold_config` → `ensure_derived` → `install_bootstrap` → `OntologyStore` → `GraphStore.open` block | **45 files**, first 8 lines byte-identical | ~400 LOC |
| `build_components(...)` on a throwaway vault | **42 files** (12 byte-identical) | ~80 LOC |
| `def _run(coro): return asyncio.run(coro)` | **28 identical copies** | ~27 LOC |
| `_write(path, frontmatter, body)` entity writers | ~40 variants, 4 incompatible signatures | ~100 LOC |
| `_write_job(...)` | 6 files, 4 incompatible signatures | ~50 LOC |
| inline `EntityType(...)` literals | 67 across 13 files | **~0 — refuted on inspection, see the ledger's `schema-builder` eviction.** They are test data, not scaffolding: the four `_schemas()` helpers are nested subsets whose differences are the point, and the one byte-identical literal is half of a deliberate contrast. |

The drift is already measurable: `test_discovery_sync_section` silently adds
`ensure_git_files()` where 44 siblings do not and nothing says why; two of the 28 `_run` copies
carry `# type: ignore[no-untyped-def]` and 26 do not. Six fixtures — `vault()`, `components()`,
a typed `run()`, `write_entity()`, `write_job()`, a schema builder — delete **~700–800 LOC**.

### What the tests reveal about `src/`

- **`core/schema.py:319` `valid_parents` has zero production callers.** 7 LOC, documented as
  "design D-2", sole caller `tests/core/schema/test_schema_composition.py:60`. A second dead function
  after `core/surface.py`. Its test asserts it works; nothing asserts it is *used*.
  **Resolved 2026-09-22 (a2kay-ryi).** `core/surface.py` deleted — it never reached the audit
  row it was written for, so nothing recorded a surface either way. `valid_parents` WIRED
  instead: `child_type_not_permitted` now names the parents that would accept the child, the
  same self-correcting shape `UnknownTypeError` already used for its `registered` set. The
  function was not dead so much as never plugged into the error that wanted it.
- **Nine private `src/` functions are imported by tests** — `_rrf`, `_identify_type`,
  `_rotate_log`, `_resolve_instructions`, `_subcommand`, `_add_verb_flags`, `_collect_kwargs`,
  `_describe`, `_is_entity_md`. Each is behaviour worth testing with no public name: either
  genuinely public and mis-named, or missing a seam. (`_MAX_*_BYTES` constant imports are fine
  — a test asserting a limit should read the limit.)
- **`GraphStore`/`SearchStore` `._conn` is drilled in 17 places** because there is no public
  count-or-inspect API. Defensible in the migration tests, which genuinely ask schema-shape
  questions; `test_real_vault.py:81-92` uses it merely to count nodes and edges.
- **No reference in-memory job-context implementation exists**, so `test_intro_regen.py` and
  `test_profile_regen.py` hand-wrote two stubs of the same protocol which have already
  diverged, and reach the code under test via `spec_from_file_location`.
- **`--strict-markers` with zero declared markers.** The suite cannot be sliced, so the
  real-substrate lane that `PROMOTE` step 3 demands does not exist —
  `tests/services/search/test_search_index.py` loads a real bge model, five files shell out to
  real `git`, nine stand up real loopback TCP, and ~51 open real DuckDB files.

### What the tests get right — do not "fix" these

`src/` held its injection seams honestly: three test-only symbols out of ~1,000, no
`if TESTING:`, no `_reset_*`, no `PYTEST_CURRENT_TEST` sniffing, and constructor-injected
`spawn=` / `probe=` / `sleep=` on `OwnerDaemon`. There is **no golden-file machinery and not a
single non-`.py` file under `tests/`** — the suite asserts on structured values, not rendered
blobs. Do not introduce syrupy. There are no custom assertion helpers, so nothing hides failure
context behind a helper frame. `tests/test_real_vault.py` honours the AGENTS.md read-only rule
carefully: env-gated via `KAY_VAULT` rather than hard-coding a path, bootstrapping into a
scratch vault under `tmp_path`, and explicitly asserting node and edge counts are unchanged
across a read.

### Test-side shelf candidates

Git-repo scaffolding (`_git` / `_init_repo` / `_clone_with_remote`, ~25 LOC, byte-identical
across 5 files) ships with `git-porcelain`. `FakeClock` (6 LOC) and `ScriptedProbe` (11 LOC) are
scripted-callable primitives with zero a2kay content. `FakeProc` (25 LOC) is a generic `Popen`
double that **must travel with `OwnerDaemon`** if that promotes — it *is* that module's test
surface, and exists only because the constructor takes injected effects.

## Lens 2 — capability archaeology

Asking of each of the 53 specs: *strip the words vault, entity, ontology, `kay://` — what is the
mechanism, and would a stranger want it?*

### A human's "no" that survives a rebuild — `services/evidence_proposals.py` (213)

*Superseded 2026-09-30 (a2kay-3ok): a dismissal now lives in the vault, on the statement's
`rejected_evidence`, and the table holds only pending matches. The analysis below describes
the design before that change.*

Its docstring states two properties as "load-bearing and easy to break by analogy with its
neighbours": the table **is not derived and reindex must not sweep it**, because it holds a
human decision with no on-disk source and dropping it would "resurrect every rejected match
forever"; and **reads join to `node`, so orphans disappear** — the subject's uri is a hash of
its content, so editing the content *is* an identity change, and the join retires the decision
with "no migration, no sweep, no orphan rows to reason about."

Generically: **content-hash identity + join-on-read = self-retiring stale decisions.** Every
"don't show me this again", muted alert, dismissed suggestion and snoozed warning has this bug,
and nearly all solve it with a cleanup job that gets the edges wrong. *Counter-argument:* it is
a table plus two queries, and `duckdb-sidecar` owns connections, not schemas. The realistic
shape is an EVOLVE adding a `durable_table()` registration the rebuild path is structurally
unable to drop.

### Propose-never-commit hybrid candidate generation — `services/evidence_matcher.py` (198)

Two passes unioned: **graph-local** (structurally connected, reads no text, so it fires before
any projection has run) and **search-widened** (FTS). Graph hits always outrank search hits
because `_GRAPH_BASE` sits above any achievable BM25 score. And the contract is hard — *the
matcher only proposes; letting a fuzzy text match silently promote anything is the exact failure
the design exists to prevent.* Link a ticket to a PR, a support email to a KB article, a
citation to a paper: same shape. This also rescues the orphaned `rank-fusion` WATCH entry —
`_rrf` alone is six lines and will never clear the deep-module bar, but RRF **plus** tiered
score floors **plus** graph∪text union **plus** a proposal queue is a coherent package.

### Findings *against* a2kay

**The derived-file predicate has fired five times, unrecorded.** `distilled-overlay`'s invariant
is valuable — a machine-written sibling that is indexer-skipped, **event-free** (so a regen job
cannot re-fire on its own output) and never synced; every watcher-driven generator hits that
loop. But five call sites independently answer *"is this path derived?"*:
`services/reconciler.py:78`, `graph_indexer.iter_indexable`, `services/migration/provenance.py`,
`services/discovery.py:_is_stub`, and the write side at `routers/entity.py:390-420`. **This is
the slugify failure mode again, in a second place, in the same week.** One `DerivedArtifact`
policy object should own it — in a2kay, not on the shelf.

**`fastmcp_server._error_wrap(drop_params=)` duplicates a framework feature — which is
deprecated.** FastMCP does ship `exclude_args` (`fastmcp/tools/function_parsing.py:181-206`), and
it composes with a2kay's wrapper: the generated schema correctly omits `file_path`. But it emits
a `FastMCPDeprecationWarning` as of FastMCP 2.14 (*"use dependency injection with `Depends()`
instead"*), against a `fastmcp>=3.4,<4` pin. Deleting the `sig.replace` saves two lines in
exchange for a shrinking API. The belt-and-braces runtime `kwargs.pop` remains defensible either
way. The `sig-rewrap` primitive proposed earlier in this document should still be dropped.

### An EVOLVE better than most of the PROMOTE list

**`plugin-surface` should be able to *describe* an extension it is not willing to execute.**
`services/jobs/manifest.py:129-158` reads a module's metadata literal via `ast.literal_eval`
without importing it, which is what lets `list_jobs` work on a vault the user has not trusted
yet. `plugin-surface` today loads plugins by calling factories and cannot enumerate an untrusted
extension. Pair it with `JobMeta`'s total-reader contract (`:29-45`):

> *"Every validator below drops a value it cannot use and falls back to the default. That is not
> politeness: discovery is a whole-directory operation, so a value that raises hides every OTHER
> job in the directory."*

Totality enforced **on the model** rather than at each call site, so a second reader cannot
forget it. Describe-without-executing plus a total metadata reader is monotonic: exposes more,
removes nothing.

### Considered and rejected

`self-correcting-errors` — `core/typed_errors.py` is entirely subclass declarations over
`a2effect`; what remains is a **convention** (`details` carry a `reason`, the valid set, a hint)
enforced by nothing, which deserves a lint rule *in a2effect*. `ingestion-constitution` — elegant,
especially the placeholder rule (an HTML-comment-only section is omitted so a surface never
advertises an empty scope), but the implementation is `re.match(r"^##")` and a dict; steal the
rule, skip the package. `surface-reconciler` — ~60 LOC of set arithmetic; the value is doctrine
the code itself calls "the Logseq lesson" (**never auto-move the orphan, report it**), and
doctrine does not ship. `bibliography` — the opposite of what I expected: its docstring records
that 651 of 687 citations are cited exactly once, so it deliberately *refuses* to extract them
all. A good example of domain that correctly stayed domain. `discovery-handshake` — 370 LOC of
which ~330 are section assemblers, but its convention belongs in whatever doc governs a2kay's
wire shapes: *a truncated payload must carry both its own total and the exact call that
un-truncates it.* `read-enrichers` — 10 LOC; the value is that `EnrichContext` is frozen and
carries no writer, so purity is by construction rather than discipline. A design note.
`migration-manifest` + `writer` — the prep-once/apply-many seam is genuinely generic, but the
defence against dbt/Alembic/Airbyte narrows it to a file-layout convention plus a validator.
Worth designing, not yet worth promoting. The **validation ratchet** — four good rules, but
`betterer`, `mypy-baseline` and SonarQube's "new code period" are dense prior art; gate on a
PyPI check and reject outright if `mypy-baseline`'s core generalizes.

> **Resolved 2026-09-19 (a2kay-oeh): rejected, on both counts.** The PyPI check was run.
> `mypy-baseline` 0.7.4 does not generalize — its `Error` is constructed only from a mypy
> stdout line by regex, its baseline is cleaned text lines matched by exact `list.remove()`,
> and its filter is a CLI `Command` over stdin, so there is no `(subject, check)` primitive to
> adopt. `betterer` is npm-only. Promotion is refused separately, on size: stripped of the
> check table and its reasoning, the layer is ~25 lines. See the EVICTED row `findings-policy`
> in `primitive-shelf.md`.

## Lens 3 — sharp edges

Resolution 0012: *a dependency that is correct, documented, and correctly used, which still hurt
a competent engineer.* The code is trivial, the discovery expensive; the shelf capitalizes the
**lesson**. ~35 candidates, 22 clearing the bar. The sizing rule holds: a sharp edge is a
*feature of* a capability package, never a package of its own.

### The six that cost someone a day

| lesson | guards | host |
|---|---|---|
| **sse-starlette poisons a process-global it never resets.** It monkey-patches uvicorn and copies `should_exit` into its module-global `AppStatus.should_exit`, which it never clears — so a poisoned global aborts the first SSE response of *every later server in the process*. Serial serves break silently. | **4 lines** | `async-scope` |
| **uvicorn's graceful shutdown never returns behind a Streamable-HTTP stream.** `should_exit` is the documented API, correctly used, and it hangs forever with no traceback. | **6 lines** | `async-scope` |
| **DuckDB ART-index corruption under upsert churn — plus the index you must *not* create.** The upsert does DELETE+INSERT against `node_prop` for every field on every write; on a large vault that alone trips *"failed to delete all rows from index"*. And an ART index on `node(title)` is both useless (the optimizer seq-scans at this scale) *and* unsafe under the same churn. Two dated debugging sessions and a counterintuitive conclusion. | 3 lines / **zero** | `duckdb-sidecar` |
| **The mcp/anyio streamable-http handshake can wedge unrecoverably *on its loop*.** Retrying on the same loop does not work — you must abandon the loop. "It took down the whole test suite." | ~14 lines | `mcp-result-wire` |
| **ruamel's `CommentedMap` must escape the parser un-copied.** `dict(parsed)` type-checks, passes every test, and silently deletes every comment a human wrote. **It recurred in a second module** — proof the lesson does not survive without being packaged. | **1 line** | `yaml-merge` |
| **`convert-md` never raises, so an upgrade *degrades* instead of failing** — and here the third party is the shelf itself. When v0.3.0 moved every engine behind `[documents]`, the bare pin kept resolving and kept importing; every PDF/docx attachment would simply have started converting to `failed`. | ~15 test lines | `convert-md` |

**This changes one verdict above.** `net_transport.py` was listed as a new package. The first
two lessons are **one lesson** — "shutting down a uvicorn-hosted ASGI app inside a scope" — and
`async-scope` already owns LIFO teardown that never strands resources. It should be an **EVOLVE
of `async-scope`**, and it moves up the queue rather than down.

### Tier 2, and their hosts

DuckDB refuses a column rename while any index exists → `duckdb-sidecar`. DuckDB FTS is a static
index, rebuild is O(corpus) not O(change), **measured at 3.2s over ~6k documents** →
`duckdb-sidecar`. The lock conflict matched by message substring → `duckdb-sidecar` should
expose `is_lock_conflict(exc)` so consumers stop pattern-matching vendor strings. `fastmcp` reads
`__signature__`, not `functools.wraps` — and schema omission is **not a security boundary** →
`plugin-surface`. Builtin-shadowing leaks `type_`/`id_` onto the wire, where the server
advertises `type_`, every LLM sends `type`, and the tool 400s forever → `lean-wire`. **The MCP
`initialize` handshake has a 30s deadline your cold start must fit** — a full re-derivation
pushed past it once the vault passed ~250 entities, and the server simply stopped reconnecting
→ `plugin-surface`.

**pydantic serializes an unset optional as an explicit `null`, and it costs real tokens.** Three
optional fields across 18 types cost ~990 chars of `"shape":null,…`. The comment says *"MEASURED,
not estimated. 6291 → 4686"* and admits the pre-implementation estimate missed exactly this. When
the response model is an LLM's context window, pydantic's default serialization is a **cost
model**, not a formatting detail → `lean-wire`.

### Two that should NOT be minted

**`jsonschema`'s `date-time` checker is silently absent by default**, so `"format": "date-time"`
validates garbage and you never find out. Real sharp edge, **no natural host** — none of the 29
packages owns JSON Schema validation. Per the sizing rule, do not mint one.

**Three launchd truths** (`bootstrap` reports failure only in a returncode; launchd runs with a
minimal PATH so a bare `uv` fails; a cold index needs more than the 30s default startup budget).
Nothing on the shelf owns launchd or macOS bundling. a2kay plus an ADR.

### Two housekeeping items

**A lesson with no source residue at all.** `fastmcp>=3.4` exists because 3.3.1 raises
`TypeError` on `ToolResult(is_error=True)` — crashing every typed-error response *and wedging the
next write on the held lock*. That compounding chain lives only in a commit body and a version
floor. It belongs in `mcp-result-wire` before it is lost.

**A stale forward-looking comment.** `core/vault/owner_lock.py:3-5` and `app.py:109-110` both say
"until the local-owner bridge lands" — it landed and was archived, and
`tests/runtime/test_serve_shared_e2e.py` proves two clients now share one serve process. The guard is
still correct and still needed; only the clause is wrong. A stale "coming soon" is how a correct
guard gets deleted by someone who thinks it was superseded.

---

## Sequencing constraint — shelf tags are repo-wide snapshots

`pyproject.toml` already records the trap above the `page-tsv` pin: the shelf's tags are
namespaced but **repo-wide**, each a snapshot of every package, so `page-tsv` and `lean-wire`
must name the *same* tag or uv sees two URLs for one package name and refuses to resolve.

Any promotion whose package depends on another shelf package therefore forces both pins onto one
snapshot — the `lean-wire` EVOLVE drags `page-tsv`'s pin with it whether or not `page-tsv`
changed. **Batch promotions that share a dependency into one change**, rather than one per
session. Independent, zero-dependency packages (`frontmatter_io`, `chunk`, `trust`, file-CAS)
have no such coupling.

This is itself a sharp edge in the shelf's tagging model, worth raising there.
