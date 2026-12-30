# Use-case tests: preparation measurements

Status: research, 2026-10-09. Feeds `openspec/changes/use-case-layer` (design §3, §3b; tasks §2).

Each section comes from one agent pass. Timings were taken under load average 7–41, with
Microsoft Defender running at ~240% CPU, so absolute numbers run high; the ratios hold. Medians of
5–15 runs.

## 1. Flakiness and inner loop

- **Flake run.** The 7 runnable scenarios ran 30 times under `-n 4`: 30/30 green. A typical run
  took 5.4 s, and 9.6–12.1 s under load spikes. None of them touches the watcher, sync or clock
  paths.
- **Lifespan services.** `build_serve_server` hard-codes 5 of them (`serve.py:159-170`), and the
  in-memory client runs the lifespan, so all 5 run in every scenario. The watcher fired 3 times
  across the 7 scenarios. Add a `services=` keyword argument. The factories already take a clock
  and a tick (`history_sweep.py:47`, `history_sync.py:328`).
- **Search order.** Keyword search has no tie-break: `index.py:566,579` order by score only. Add
  `, c.cid`. Every "the first result is" step depends on it.
- **search-warm.** It waits `SETTLE=30` s (`search_warm.py:43`), then loads the real embedder,
  which turns search from keyword-only to hybrid (`query.py:248`).
- **Time.**
  - `datetime.now` is not injectable at `routers/entity.py:227,686`, `core/entity.py:108`,
    `files/store.py:199,288` and `graph.py:359` (expiry against today). Test data should use
    dates in 2099.
  - A version hashes the frontmatter, including `updated` to the second (`version.py:59-65`).
    Never assert a literal version.
  - Ids are max+1 (`placement.py:181`), so they are deterministic in a fresh vault.
- **Inner loop.**
  - Collecting all 212 scenarios takes 0.17 s. Of the 6.7 s wall, 3.2 s is `import a2kay.serve`.
  - `-m "spec(cap='vault-search')"` selects 32 of 212 in 0.1 s, through a small plugin.
  - pytest-testmon ❌: it tracks `.py` files only and crashes under `-p no:cacheprovider`.
  - A map from src files to scenarios ❌: only 3 of 59 specs name a source path.
- **mutmut 3.8.0** ✅ feasible.
  - Settings: `source_paths`, `only_mutate`, `-p no:xdist`.
  - `core/cursor.py`: 135 mutants, 2 min 53 s on 4 workers, 62 survived. Check them with
    `mutmut show` before trusting the number.
  - A module whose tests build vaults will be 5–10× slower.
- **pytest-bdd.**
  - One unregistered tag fails collection of the whole `test_<domain>.py`.
  - A duplicate scenario name in one file silently drops the earlier scenario.
  - 9.0.0 (2026-09-30) drops `__scenario__`. Pin `<9`.

## 2. CLI, jobs, git

**CLI cost.** Every subprocess call takes about 2.6 s, `--help` and `token` included, because
`__main__.py:10` imports `a2kay.serve` eagerly (2.7 s) along with `app` (1.25 s). Bead
`a2kay-fzb5`.

| call, in-process (warm) | ms |
|---|---|
| init | 106 |
| doctor | ~230 |
| token | 2 |
| create / read | 293 / 198 |

- The features hold 168 CLI calls: about 7.6 min as subprocesses, about 37 s in-process.
- **Jobs and git, ms:**

  | operation | ms |
  |---|---|
  | spoke start / stop | 339 / 190 |
  | job with no ctx call | 796 |
  | job with a ctx call (the first call costs ~3 s) | ~3,500–4,200 |
  | create with a history commit / without git | 310 / 49 |
  | `lfs_setup` at boot | 376 |
  | LFS push / fetch | ~320 each |
  | serve over HTTP, until the port opens (load 41) | 6,600 |
  | clone of the checkout (version-skew scenarios) | 12,600 |

- **`a2kay-azii` is live.** This user has 547 processes against a 256 limit, so all 3
  profile-regen scenarios fail.
- **`a2kay-eabf`** bites only with `pytest -s`.
- **In-process problems.**
  - The owner lock lets a write through from the same process. "Refused while serving" needs a
    subprocess.
  - `verbs.main` never closes components (`a2kay-zki9`).
  - The in-memory server's loop sits idle between steps, so steps must drive the background
    services themselves.
- **Runner.**
  - CLI in-process, with chdir and setenv for HOME, config home and PATH.
  - A subprocess (`sys.executable -m a2kay`) only for HTTP serve, bridge and "refused while
    serving".
  - git and jobs as real child processes.
- **Parallel.** A fake `launchctl` on PATH plus a tmp HOME makes every scenario parallel-safe.
  Scenarios that must run serially: 0.

## 3. Startup and per-scenario cost

- **Bytecode.** `PYTHONDONTWRITEBYTECODE=1` is set in agent environments, so every process
  recompiles about 4,000 modules. `import a2kay.serve` takes 4.5 s that way and 2.0 s with a
  cache (`PYTHONPYCACHEPREFIX`).
- **Heavy imports.** fastmcp costs 1.2 s, beartype included. numpy (0.7 s) comes in only through
  `sqlite_vec` at `index.py:44`.
- **Phases of one scenario, ms:**

  | phase | ms | what dominates |
  |---|---|---|
  | `init_and_build` | 148 | ontology YAML parse, 50–106 |
  | `build_serve_server` | 155–175 | `build_identity`: 2 git forks, 122–141 |
  | client enter | 87–97 | history-sync first tick, 48 |
  | first find / create | 25 / 27–31 | one git `is_repo` fork each |
  | find | 4 | |
  | client exit | 4 | |

  About 10 git forks per scenario dominate. The MCP layer does not.

- **Per test:**

  | test | median |
  |---|---|
  | core unit | 0.6 ms |
  | `test_entity_router` | 243 ms |
  | scenario | 724 ms |

  - Warm, `-n0`: the scenarios take 10.1 s and the router file 9.7 s.
  - `-n auto` doubles small runs.
- **Levers, stacked:**

  | step | ms per scenario |
  |---|---|
  | baseline | 614–672 |
  | cache `build_identity` | 449 |
  | services off | 336–371 |
  | cache `is_repo` | 289–316 |
  | ontology cache | 219–288 |
  | one shared server, no reset (lower bound) | 25–30 |

  - Copying a template vault: no win.
  - In-memory entity store ❌: it builds no graph or search index.
- **Fast profile:** 250–300 ms per scenario, about 1.2× a router test.
- **Projection, the 145 scenarios with no cost tag:** 104 s serial today and about 44 s with the
  fast profile; at `-n auto`, about 7–15 s.

## 4. CPU attribution, one full `-n auto` run (428 s)

| what | cpu-s |
|---|---|
| pytest tree | ~1,281 (852 user + 429 sys) |
| Defender above idle | ~815 (277% during the run, 86% idle) |
| CLI children | ~128 (17 spawns × 7.5) |
| job children | ~113 |
| Fortinet | ~122 |
| git (6,216 spawns, undercounted) | 36+ |

- **H1, an index database per vault: refuted.** `search.build` took 9 cpu-s.
  - The real per-vault cost is `OntologyStore.load`: 1,401 calls and 195 cpu-s, about 15% of the
    run.
  - It uses `YAML(typ="rt")` and re-parses the pack files for every vault
    (`ontology_store.py:39,204`). Bead `a2kay-0lyz`.
- **H2, models reloaded: small.** 20 `Llama()` loads cost about 100–150 cpu-s.
  - `routers/discovery/test_search_router.py:61` loads the real model with no `model` mark.
- **H3, LLM calls: refuted.** None were made.
- **H4, child processes re-import: the CLI, not the jobs.** `python -m a2kay --help` costs
  6.5 cpu-s.
- **H5, Defender: the largest item.**
  - One `git rev-list` took 4.4 s wall against 0.2 s of CPU.
  - About a third of pytest's CPU is system time.
  - A per-process proof needs `mdatp` statistics, which are off; turning them on is a config
    change for the owner or IT.
- **H6, overlapping runs: supported.** At least 3 other sessions ran pytest during the window.
  Bead `a2kay-riux`.

## 5. Git checks (Fable review)

- **The checks are the whole fork budget.** On a vault that is not a repo, the checks are every
  fork. A filesystem probe plus a per-process identity cache take them to zero.
- **Version identity.**
  - Cache it per process. This is more correct, not just cheaper: a daemon must advertise the
    code it runs, not the code on disk after a `git pull`.
  - Use one fork instead of two.
  - Fast path with no fork: read `.git/HEAD` and the refs. An equal sha means attach.
  - ❌ baking it in at install (an editable install goes stale), ❌ mtimes.
  - **Open question.** Commit counts are not comparable across branches or worktrees. Decide
    what a sha mismatch means.
- **`is_repo`.**
  - Use a filesystem probe that walks up the folders and accepts `.git` as a file. Today's
    `rev-parse` is also true for a vault nested inside another repo.
  - No cache is needed: the stats are cheap.
  - The probe fixes `a2kay-ojmi`: a `safe.directory` refusal today makes the vault silently
    untracked.
  - `_git_env` leaks `GIT_DIR` and related variables into every call (`a2kay-qmjt`).
- **Sync.**
  - Gate the first tick on the probe and move it off the event loop (`a2kay-0g2s`).
  - `MergeLock` must parse the `gitdir:` pointer.
- **LFS.** Gate it on the probe. Use one `config --list`. Cache a positive answer per process.
- **❌ in-process git for commits.** libgit2 and dulwich do not run LFS filters. One commit per
  verb costs about 6 forks, which is acceptable.
- **Unmeasured Defender costs.**
  - The sqlite journal mode: DELETE mode creates a file per transaction.
  - Writable bytecode (`PYTHONPYCACHEPREFIX`).
  - Running the suite in a Linux container with the checkout inside the VM, not bind-mounted,
    may hide it from Defender. Verify before relying on it.

## 6. Test data

**One-time build:**

| world | build (wall / cpu) | files | embedding (n=1) |
|---|---|---|---|
| coldvault, 890 entities | ~7.2 s / 3.8 cpu-s | 925 | 16 s |
| retrieval-eval vault, 378 entities | ~2.0 s / 1.6 cpu-s | 413 | 6.4 s |

**Per scenario:**

| strategy | cost | new files |
|---|---|---|
| shared read-only world | 0.10–0.31 s | 0 |
| inline seeding on an empty vault | 0.60 s, plus 0.044 s per entity | 43, plus 1 per entity |

- Copying a world: a directory `clonefile(2)` takes 0.015 s. `cp -c -R` and copytree take
  about 1 s. Opening a world (components plus session) costs 0.4–0.7 s and dominates either
  way.
- **Break-even against a cloned world:** N ≈ 3–8 entities for a small world, N ≈ 15 for
  coldvault.
- **Volume needs.** Only `walk_what_surrounds_an_entity` (22 claims) and
  `react_to_a_committed_change` (6 projects) need volume. Exact-set assertions mean a shared
  world fits about 7–10 of the 212 scenarios.
- **Plan.**
  - Inline seeding stays the default.
  - Named worlds (`harbor-volume`, optionally `cold`) are cached across runs at
    `~/.cache/a2kay-tests/worlds/<name>-<sha>/`. The key covers the builder, the datasets, the
    pack YAML and the `src/a2kay` source. Build into a temp directory, then rename it into
    place; close `Components` before caching.
  - Each scenario gets a directory clone, falling back to copytree.

## 7. Git fork audit (exact counts)

Counts are Python forks; children are extra. Medians of 5 runs.

| op | plain vault | git+lfs | +remote |
|---|---|---|---|
| server build | 2 (identity) | 2 | 2 |
| boot | 7 (`is_repo` ×7) | 20 | 37 |
| find / read | 0 (1 on the first verb) | 0 | 0 |
| create / update / move / attach text / delete | 2 | 11 | 11 |
| attach binary | 3 | 12 | 12 |
| idle, per 10 s | 2 | 4 | 14 |

- **Write latency.** A git-vault write takes 320–366 ms (a delete 622 ms, a binary attach
  1,475 ms), against ~50 ms on a plain vault.
- **Cost of one fork.** 23–31 ms wall and 13–17 ms CPU, about 90% of it exec plus Defender.
  Defender's own CPU is not counted.
- **Full suite.** 3,600 tests, 13 min, 1,410 cpu-s. 9,045 git processes plus about 1,100
  children.

  | call | count |
  |---|---|
  | `is_repo` | 3,162 |
  | `config` | 997 |
  | `rev-parse --git-dir` | 478 |
  | identity `rev-list` | 415 |
  | maintenance | 336 |

  The identity `rev-list` alone used 762 s of the 3,107 s total git wall: 884 ms median each,
  because it walks the whole history.
- **Commit policy.** One commit per outermost scope, synchronous, with the scope held
  (`core/writes/write_scope.py:165`).
  - (i) Cache the probes ✅: 11 → 5 forks per git write; zero on a plain vault.
  - (ii) Background queue ❌: no CPU saved, and it breaks the spec.
  - (iii) Coalescing window ❌: ADR 0040 rejects it explicitly.
  - (iv) In-process library ❌: no LFS filters.
- **Bugs.**
  - The LFS post-commit hook runs on every commit, against the spec ("skip client-side hooks").
    Fix: `-c core.hooksPath=/dev/null`.
  - `git maintenance run --auto` runs after every commit.
  - `health()` forks twice per call.
  - `app.py:278` always builds `GitHistory`, so a vault that is not a repo still pays about 9
    forks per server.
- **Savings.**
  - About 4,800 of 10,150 launches per full run (47%).
  - About 90 cpu-s (6% of suite CPU) plus the Defender scans, which are uncounted.
  - Plain scenario: ~15 forks → 0.
- **Order.**
  1. Per-process identity cache plus a filesystem `is_repo` probe.
  2. One shared `MergeLock`, and `health()` with no forks.
  3. Commit with `-c core.hooksPath=/dev/null -c maintenance.auto=false`, and cut
     `commit_paths` from 7 forks to 4.
  4. Cache upstream/ahead in history sync.

## 8. Full suite against the 2-minute budget (after reboot, 14 workers)

| run | wall | CPU (user+sys) |
|---|---|---|
| `just test-fast` | 300 s (422 and 513 s on repeats) | 876 s |
| `just test` | 327 s | 925 s |
| `-n 7` | 560 s | 1,117 s |

- **Coverage** adds 9%. It is not the lever.
- **Where the time goes.** Summed test time is 3,758 s.
  - The history tier (sync, LFS, merge lock) takes about 1,300 s, 35%.
  - E2e and CLI subprocess tests take about 400 s.
  - The 167 tests of 5 s or more take 66% of the time.
  - Fixture setup takes 18%.
- **Waiting, not computing.** All 14 workers together use 0.5–6 cores. System time is 36%.
  - The same tests take 5–8× longer inside the full run than alone (`history_sync.py`: 575 s
    against 103 s).
  - Halving the workers did not speed them up, which points at Defender and Fortinet checking
    each fork.
  - There is no tail: the workers are evenly loaded.
- **The markers do not mark the slow tests.** `git` and `subprocess` exist only on the use-case
  scenarios.
- **Plan.**
  1. Superseded duration-tier proposal: excluding expensive scenarios from the inner loop was
     estimated at about 100 s. Current rule (2026-12-30): `just test <path>` selects work;
     every test in a reached suite runs in the gate, under one 10 s CPU limit.
  2. Run unscanned: a Defender or Fortinet exclusion, or a Linux container. This is the only way
     the full gate reaches ≤2 min. Unverified.
  3. Fewer git forks (`a2kay-ekuh`): about −70 s wall.
  4. Ontology cache: −14 s.
  5. Lazy imports: −5 to −14 s.
  6. Duplicate clusters: −4 to −7 s.
- **Projection.** The full gate on this laptop without item 2 lands at about 180–220 s.

## 9. Git environment benchmark (init plus 20 commit cycles, ~105 git execs; git 2.53, M3 Max)

| variant | wall | CPU |
|---|---|---|
| host baseline | 2,590 ms | 1,370 ms |
| host, `maintenance.auto=false` + `gc.auto=0` | 2,220 ms (−14%) | 1,200 ms |
| host, all test settings | 2,300 ms | 1,250 ms |
| host RAM disk / clonefile template | no gain | |
| OrbStack container, the container's own filesystem | **110 ms** | 110 ms |
| container tmpfs | **80 ms** | 80 ms |
| container on a bind mount | 1,120 ms | ≈ wall |

- **Cost per process:** about 25 ms on the host against about 1 ms in the container. The host cost
  is macOS process start plus the endpoint-security scan. Disk speed and git settings are not the
  cost.
- **`maintenance.auto=false`:** every commit otherwise starts a second process,
  `git maintenance run --auto --detach`.
- **Fakes ❌.** pyfakefs and a fake git: git is a separate process, and sqlite's C file layer
  bypasses Python's `os`/`io`.
- **Test git config.** Set it through the environment, so it also reaches a2kay's own git calls:
  - `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null`
  - `GIT_CONFIG_COUNT`/`KEY_i`/`VALUE_i`: `maintenance.auto=false`, `gc.auto=0`,
    `core.hooksPath=/dev/null`, `commit.gpgSign=false`, `init.templateDir=`, `user.name`,
    `user.email`
- **Not yet measured:** container numbers for shell-driven git only. Python, uv and sqlite
  inside the container are next.

## 10. The full suite in an OrbStack container (code on the image's own filesystem)

| | host | container |
|---|---|---|
| `just test-fast` wall | 300–513 s | 232–259 s |
| CPU (user+sys) | 876 s | 2,220–2,400 s (9.3–9.6 of 14 cores busy) |
| passed / failed | 3,392 / 0 | 3,384 / 8 |
| `test_history_sync.py` in the run / alone | 575 s / 103 s | 32 s / 12.4 s |
| peak memory | – | 14.0 of 15.7 GB |

The model tests ran in the container, from a read-only mount of the HF cache.

- **The wall floor is now real work, not waiting.**
  - `contracts/test_intro_routes.py::test_every_route_runs@coldvault` alone takes 200–221 s.
  - The per-test setup of `test_search_matches.py` takes 264 s in total.
- **The CPU is higher in the container.** That is unexplained. Candidates: the model tests and
  OpenBLAS threads. Unmeasured.
- **The 8 failures.**
  - 2 tests call `launchctl` without the `macos` mark.
  - 1 version-skew test: the image has no `.git`.
  - 3 job tests hit the `RLIMIT_NPROC` cap: on Linux it counts every thread, and OpenBLAS cannot
    start threads. This is a real flaw for a busy Linux deployment.
  - 2 tests: `.xlsx` is refused, because `python:3.12-slim` has no `/etc/mime.types` and
    `mimetypes` returns `None` (`attachments.py:97`). The shipped `Dockerfile` has the same base,
    so the shipped image has this bug.
- **One change, then a run of `test_entity_router.py`:**

  | option | turnaround |
  |---|---|
  | rebuild the image | ~21.5 s |
  | a long-lived container, `docker cp` + exec | ~12 s |
  | host | 13–45 s |

- **Traps.**
  - A `chown -R` in the code layer rewrote the venv: an 11 GB image and 49 s rebuilds.
  - macOS `tar` adds `._*` files unless run with `COPYFILE_DISABLE=1 --no-mac-metadata`.
  - `uv.lock` pins CUDA torch on Linux: about 4 GB of NVIDIA wheels in a CPU-only image.

### 10b. `just test-container` against host `just test` (2026-10-10)

The make targets of `scripts/prune/test.Dockerfile`: the code is copied into the image, the model
cache is mounted read-only, and `llama.cpp` is built for CPU so the `model` tests run. Same tree,
back to back, 14 cores, no other container running.

| | host `just test` | `just test-container` |
|---|---|---|
| wall, whole target | 337 s | 56.5 s (6.0× faster) |
| pytest alone | 328 s | 51.6 s |
| CPU (user+sys) | 813 s | – (inside the VM) |
| host load before / after | 11 / 17 | 9 / 13 |
| passed | 2,603 | 2,603 |
| failed | 0 | 2 |

- **The suite is smaller than in the table above** (2,616 items, not ~3,400): a different tree state.
- **A rebuild after a code change takes ~30 s**; the dependency layers stay cached while the
  requirements exported from `uv.lock` do not change.
- **The 2 container failures** are `XPASS(strict)`: the scenarios "the job writes the overlay and
  leaves the handwritten profile alone" and "editing the profile regenerates the overlay…" carry
  `@known_bug:a2kay-azii` and pass on Linux. The bug shows on macOS only.
- **The earlier container failures are gone:** `media-types` (`.xlsx`), `git-lfs` (binary
  attachments), and the model cache mount (the `model` tests).
- **`pyrefly` differs in file mode.** `pyrefly check src tests` inferred an unannotated `fastmcp`
  method (`Client._connect`) as `Unknown` in the container only; `pyrefly check` with no paths did
  not. One test was restructured so both agree; the cause was not chased.

## 11. Other opportunities (one full run: 318 s wall, 3,986 s summed, 730 s of it setup)

| # | opportunity | evidence | saved |
|---|---|---|---|
| 1 | `xdist_group` on `test_result_invariants.py` and `search/test_search_matches.py` | their module fixture was built on 11 and 10 workers | ~135 summed s, ~10 s wall |
| 2 | Session git template for the history tier, cloned per test | setup costs 7–27 forks per test, ~600 of the tier's 3,108 | ~250 summed s, ~18 s wall |
| 3 | CLI subprocess tests moved in-process | a spawn takes ~20 s in the suite and 2.6 s alone; `doctor` 40 s, `verify_attachments` 42 s, `init_only` ×6 ~85 s | ~170 summed s, ~12 s wall |
| 4 | One shared rig for the ~20 read-only `sensitivity/test_surfaces.py` tests | 165 s of setup for 32 tests | ~110 summed s, ~8 s wall |
| 5 | `PYTHONPYCACHEPREFIX` for the workers | 12–13.5 s of startup per worker, against 4.9 s warm | ~80 cpu-s, ~7 s wall |
| 6 | Non-test gates in parallel | 24 s serial today | 10–20 s wall |

- **Together:** about 318 s → about 250 s wall on the host.
- **❌ not worth it:**
  - Sleeps: test code waits only 63.5 s in total.
  - SQLite journal mode: the sidecar already uses WAL.
  - tmp retention.
  - Pack-file copies.
  - pytest plugins.

## 12. Shelf extraction candidates (scan of 155 modules)

`typed_errors` is not a blocker: a shelf package raises its own error, and a2kay translates it
at the seam.

| # | a2kay module | shelf home | tests moved | LOC | effort |
|---|---|---|---|---|---|
| 0 | `core/vault/sections` + `services/search/chunk.py` | evolve `any-markdown` | 43 | 490 | M |
| 1 | `services/search/match.py` | new `fts-query` | 50 | 147 | S |
| 2 | `owner/login_item.py` | new `launchd-agent` | 14 | 169 | S |
| 3 | `core/vault/attachments` + media-type sniff | new `any-file` (fixes `a2kay-6cqa` at the root) | 29 | ~190 | S–M |
| 4 | `core/files/file_pattern.py` | new `path-pattern` | 22 | 108 | S |
| 5 | `services/audit_store.py` | new `jsonl-log` (a2kit has the same code) | 13 | 164 | S |
| 6 | `services/jobs/schedule.py` | new `due-schedule` | 27 | 90 | S |
| 7 | `core/writes/leases` + `transport/spoke_auth` + `server_token` | new `asgi-token-gate` | 17 | 208 | M |
| 8 | `core/vault/owner_lock.py` | new `process-lock` | 6 | 93 | S |
| 9 | `core/time_interval.py` | new `partial-time` | 20 | 74 | S |
| 10 | `cli/verbs.py` flag derivation | new `verb-cli` (3 copies: a2kay, a2web, a2kit) | 18 | ~120 | M |
| 11–15 | `owner/clients`, `jobs/trust`, `transport/version`, `menubar/worker`, `core/off_loop` | `mcp-clients`, `dir-trust`, evolve `git-porcelain`, evolve `async-scope` ×2 | ~22 | ~280 | S |

- **Total:** about 300 tests and about 2,000 LOC leave a2kay.
- **Free deletes**, where nothing moves:
  - `cli/verbs.py:_KIND_EXIT` duplicates a2effect's `cli_exit_code`.
  - The two rank-fusion copies diverge; unify them locally.
  - `core/vault/constitution.py` becomes a call over `any-markdown` sections.
- **Stays in a2kay:**
  - The naming and derivation rules: `verb_derivation`, `mcp/server`, `embed` policy.
  - The write and commit topology: `write_scope`, `call_context`, `events`.
  - The identity and version rules: `version`, `fingerprint`.
  - Policy over `git-porcelain`: `history`, `history_sync`.
- **Later:** `rerank` (heavy torch dependency) and the job runner's rlimit preexec.

## 13. Testing the costly layer (Fable)

- **General verdicts.**
  - Swapping the engine (Postgres → SQLite) ❌: the two drift apart.
  - Tuning the real engine ✅ first.
  - A fake checked by the same contract suite as the real layer ✅.
  - Record & replay: ✅ for external APIs, ❌ for a stateful local layer.
  - One real test per domain: a smoke check only.
- **Where to fake.** At the process seam, not at the port. `a2kay-oub` lived in `_screen`, a pure
  path-policy function that runs before git. A port fake (`NullHistory`) skips it.
- **Design.**
  1. A `RecordingHistory` that fakes only `_commit`.
  2. An autouse check after every scenario: nothing refused, nothing held back, not degraded,
     every touched path in exactly one recorded commit.
  3. Parametrized `refused()`/`_screen` tables over every path shape a verb emits.
  4. About 15 adapter contract tests on real git.
  5. The `history` domain stays Gherkin on git.
  6. The full matrix on git runs nightly.
- **"No architecture fixes an absent example":** `oub` escaped because no scenario named a note
  `token`.

## 12b. Shelf extraction, next wave (scan 2026-10-09, after batches 1–4)

One read-only pass, not cross-checked. Paths under `src/a2kay/`. Tests counted as `def test_` that
move.

| # | a2kay code | shelf home | what it does | LOC out | tests out | effort | verdict |
|---|---|---|---|---|---|---|---|
| 1 | `core/vault/sections.py:58-355` | evolve `any-markdown` | fits a body into a byte budget: whole, lead plus outline, or line parts | ~290 | 26 | M | ✅ left behind by the sections move |
| 2 | `core/files/frontmatter_io.py`, `core/files/document.py`, `core/version.py:39-78,114-206`, `core/schema/coerce.py:36-60` | new `any-frontmatter` | comment-keeping frontmatter read/write, atomic save, content-hash versions, checked write | ~360 | 29 | S–M | ✅ ledger `frontmatter-coerce` is past its promote count |
| 3 | `owner/daemon.py:34-83,148-325` | new `proc-supervisor` | keeps one child alive: probe, start timeout, restart budget, backoff, log rotation | ~280 | ~12 | M | ✅ |
| 4 | `mcp/server.py:61-155` | evolve `mcp-arg-errors` or new `mcp-error-wire` | any tool exception → `is_error` result with the error envelope | ~95 | 2 | S–M | ✅ a2web has a copy (`error_wire.py`) |
| 5 | `core/events.py:52-104` | new `event-bus` | in-process publish/subscribe with scoped subscribe | ~50 | 6 | S | ✅ |
| 6 | `core/vault/slug.py`, `core/secret_names.py:19-45` | evolve `any-file` | transliterated slug; secret-file name patterns | ~85 | 6 | S | ✅ |
| 7 | `services/derived_store.py`, `services/indexes.py:47-67`, `services/graph_store_schema.py:173-208` | evolve `sqlite-sidecar` | damaged sidecar set aside and rebuilt; rebuild on schema change | ~100 | ~2 | S | ✅ |
| 8 | `services/jobs/runner.py:36-201`, `jobsdk/main.py:39-66` | new `proc-run` | subprocess under rlimits, timeout, JSON in, one marked JSON result out | ~180 | ~5 | M | ✅ |
| 9 | `core/cursor.py` | evolve `page-tsv` | opaque keyset cursors bound to a query fingerprint | ~119 | 3 | S | later: next page-tsv change |
| 10 | `owner/bridge.py:120-152` | adopt `mcp-bridge` | copy of `build_bridge` | ~33 | 0 | S | ✅ missed adoption |
| 11 | `serve.py:181-208` | adopt `async-scope` | hand-written exit stack and task cancel | ~25 | 0 | S | ✅ missed adoption |
| 12 | `core/json_util.py` | delete, use pydantic `to_jsonable_python` | evicted by the ledger, 6 references left | 23 | 0 | S | ✅ |
| 13 | `services/search/rerank.py:65-176` | evolve `anyembed` | lazy offline cross-encoder | ~110 | 0 | S–M | later: torch, one consumer |
| 14 | rank fusion in `search/fuzzy.py`, `search/query.py` | evolve `fts-query` | RRF k=60, written 3 times | ~15 | 1 | S | later: dedupe in a2kay now |
| 15 | retry loops in `history.py`, `history_sync.py`, `owner/daemon.py` | with row 3, or `tenacity` | three backoff loops | ~30 | 0 | S | later |
| 16 | `services/search/index.py` | new `hybrid-index` | FTS5 + sqlite-vec chunk store, embedding cache | ~600 | ~60 | L | later: `Visibility` and kinds run through every query |
| 17 | `services/history_sync.py` | evolve `git-porcelain` | fetch/merge/push state machine | ~400 | ~10 | L | later; `history._merging` repeats `git_porcelain.merge_in_progress` now |
| 18 | `core/writes/own_writes.py`, `services/watcher.py:143-172` | new `fs-watch` | debounced watch dropping the program's own writes | ~85 | 0 | S–M | later: no tests leave |
| 19 | `core/writes/body_edits.py` | — | exact-text edits | 40 | 3 | — | ❌ refusal texts are wire contract |
| 20 | `menubar/state_view`, `bibliography`, `fingerprint`, `suggest`, `jobs/triggers` | — | product logic or one-liners | — | — | — | ❌ |

`owner/attach_recipe.py` (79 LOC, 4 tests) goes with `mcp-clients`.

## 12c. Test helpers on the shelf (scan 2026-10-10)

One read-only pass, not cross-checked. Rule that came out of it: a test double moves into the
`testing` submodule of the shelf package that owns the thing it fakes. No separate testkit
package.

| helper | a2kay location | verdict | home / reason |
|---|---|---|---|
| hermetic git env plus a `git(cwd, *args)` runner | `tests/conftest.py:206-247`, 12 copies of `_git` | ✅ | `git_porcelain.testing`; the git-porcelain tests have 3 versions and 4 `_git` copies of their own |
| fake `launchctl` | `tests/owner/test_owner_login_item.py:34,90` | ✅ | `launchd_agent.testing`; a near-identical copy is in the launchd-agent tests |
| hermetic LLM env (provider keys removed) | none in a2kay; a2web `tests/conftest.py:297-338` | ✅ | `anyllm.testing`; the anyllm tests remove the same keys one test at a time |
| pytest-bdd step library (calls, subjects, actors) | `tests/usecases/steps/*` | ❌ | one consumer; nothing else uses pytest-bdd |
| dotted path / subset match | `tests/usecases/steps/values.py` | later | no a2kay imports, but one consumer |
| tag hooks (`known_bug`, `pending`) | `tests/usecases/conftest.py:401-420` | later | one consumer |
| envelope reader | `tests/usecases/conftest.py:325` | later, stays SHELVED | a2web pins a2effect 0.1 (v1 fields), a2kay 0.2; trigger: a2web on ≥0.2. There is no shelf ledger entry yet, though design §4 says there should be |
| in-memory MCP client wrapper | many | ❌ | `fastmcp.Client(server)` already is one; a2web dropped a wrapper |
| HTTP test client, free-port server | — | ❌ | Starlette `TestClient` / httpx `ASGITransport`; `async_scope.asgi.serve_asgi` |
| MCP wire snapshot gate | `tests/contracts/test_mcp_tool_list.py`, a2web `wire_harness.py` | later | two consumers, shapes still differ |
| fake embedder | `tests/conftest.py:290-314` | later | `anyembed.testing` on a second consumer |
| `RecordingHistory`, rigs, clock offset | `tests/_*.py` | ❌ | a2kay types |

Also found: the free-port probe in `tests/usecases/conftest.py:133-139` binds a port and then
releases it, so another process can take it first.
