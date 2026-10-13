## 1. Foundation (spike, done)

- [x] 1.1 `pytest-bdd` dev dependency; markers for actors, costs and `pending`.
- [x] 1.2 `tests/usecases/` with README (domains, tags), STEPS.md and the `agent` fixture.
- [x] 1.3 Two journeys runnable: `index/find_then_read`, `attachments/attach_a_file`.
- [x] 1.4 Inventory: 39 goals, 212 scenarios written; unimplemented ones tagged `@pending`.

## 2. Groundwork (design §3 isolation, §6 speed)

Speed and CPU first, because each of these makes the whole suite cheaper, not only the scenarios:

- [x] 2.1 Ontology load cache keyed on file bytes; `typ="safe"` where no round-trip is needed
      (`ontology_store.py:39,126,204`). About 180 cpu-s per full run.
- [x] 2.2 `functools.cache` on `build_identity` (`transport/version.py:34`); cache `_tracked` /
      `is_repo` per instance (`history.py:159`, `history_sync.py:484,489`). About 280 git spawns
      per run, and 120–140 ms per scenario.
      Done: identity cached per process, one fork; `is_repo`/`git_dir` are a filesystem probe
      (`history.py`), used by `GitHistory`, `MergeLock` and history sync. Kept parsed models
      rt-YAML (cache on bytes, not `typ="safe"`). Open: `-c core.hooksPath=/dev/null -c
      maintenance.auto=false` on server commits needs `git_porcelain.commit_paths` to take
      config or env (shelf change, `a2kay-a61d`).
- [ ] 2.3 Lazy `serve` import in `__main__.py:10` (`a2kay-fzb5`) and lazy `sqlite_vec`/numpy
      (`services/search/index.py:44`). About 2.5 s per CLI call.
      Done: lazy `serve`, `main(argv=None)`. Open: lazy `sqlite_vec`/numpy.
- [ ] 2.4 Autouse embedder fake unless `model` (`a2kay-kg4o`); mark `routers/test_search_router.py:61`
      `model`; one `xdist_group("model")` so one worker loads the model, not ten. Fake LLM provider.
      Done: autouse hash-vector fake of `embed_documents`/`embed_long_documents`/`embed_query`
      (`tests/conftest.py`). Open: the `xdist_group`, the fake LLM provider.
- [x] 2.5 `services=` on `build_serve_server` (`serve.py:159-170`). The `agent` fixture starts none;
      a scenario starts only the service it tests, with `clock=`/`tick=`.
- [x] 2.6 Tie-break on keyword search (`, c.cid` at `index.py:566,579`).

Isolation:

- [x] 2.7 Autouse hermetic env in `tests/conftest.py`: `A2KAY_CONFIG_HOME`, `HOME`,
      `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1`, clear other `A2KAY_*`, and an autouse
      fake `launchctl` that refuses.
- [ ] 2.8 Fix `a2kay-azii`, `a2kay-eabf`, `a2kay-1tga`.
- [x] 2.9 In-process CLI runner: `main(argv)` in `__main__`, `verbs.main(argv, components=None)`
      with close in `finally` (`a2kay-zki9`), cwd/`--vault` threaded through `_run_*`. A
      subprocess (`sys.executable -m a2kay`) only for HTTP serve, bridge and "refused while
      serving".
      Done: `steps/owner.py`; `a2kay-zki9` fixed (`verbs.main` closes in `finally`). The
      subprocess is used whenever this process serves the vault (the lock is reentrant).
- [x] 2.10 Actor fixtures: `someone else`, `owner`, `scheduler` (spoke rig), `git_vault`.
- [x] 2.10b Every scenario vault is a git repository (`git init` before build, local identity,
      `core.hooksPath=/dev/null`); `@git` is kept only for scenarios that need a remote or LFS.
      Lands after `a2kay-ekuh`, so a write costs 5 forks, not 11.
      Done 2026-10-09: `git init`, `a2kay init`, one commit, then the build. Measured: a write
      costs 7 git forks (ls-files, check-ignore, add, rev-parse, diff, commit, rev-parse), about
      220 ms each under Defender; the same 107 scenarios went from 33 s to 103 s wall
      (114 → 297 cpu-s). Kept, as the design says; the fork count is the lever.
- [x] 2.10c Gate per design §3a-revised: every scenario on real git; path-shape tables on
      `RecordingHistory` (only `_commit` faked) at unit level. The recording history in plain
      scenarios and its autouse invariant are retired (a2kay-myym, owner 2026-10-12): real git
      cost 2 s more over all 224 scenarios on the dev box, and the invariant never ran in the gate.
- [ ] 2.11 `wait_until`; a clock seam in `build_components`; port 0 and a known-dead port;
      overridable package path for `build_identity` (version-skew scenarios: 20 s → 7 s).

Guards:

- [ ] 2.12 Checks in `just check`:
      - every `@spec` tag names a capability;
      - every folder matches its domain;
      - every step matches STEPS.md;
      - scenario names are unique per domain;
      - no `@pending` scenario whose steps all exist.
- [ ] 2.13 `spec(cap)` and `feature(name)` markers for the inner loop. Pin `pytest-bdd<9`.
- [ ] 2.13b Mark the existing slow tiers: the history tests `git`, the e2e/CLI tests `subprocess`,
      the coldvault contracts `slow`. A `just test-loop` target runs
      `-m "not git and not subprocess and not net and not model and not slow"` with `-n0` under 25
      selected tests, and is ~100 s for the whole suite. The gate still runs everything.
- [ ] 2.13c Unit-suite speed (research §11): `xdist_group` for the shared module fixtures; a
      session git template for the history tier; CLI subprocess tests moved in-process (keep the
      process-boundary ones); one shared rig for read-only sensitivity tests; `PYTHONPYCACHEPREFIX`;
      non-test gates in parallel; split `test_every_route_runs@coldvault` (200 s, `a2kay-pd3j`).
- [x] 2.13d Test git config through the environment: `GIT_CONFIG_NOSYSTEM`, `GIT_CONFIG_GLOBAL=/dev/null`,
      `maintenance.auto=false`, `gc.auto=0`, `core.hooksPath=/dev/null`, `commit.gpgSign=false`,
      a local identity.
- [x] 2.13e ~~Optional container runner for the agent loop~~ — dropped (`a2kay-sf3n`): development
      moved to a Linux dev box with no Docker, where the gate runs flat on the host; the container
      path (test image, queue) is removed.
- [x] 2.13f One layer at a time: `just test-fast tests/usecases` or `just test-fast
      --ignore=tests/usecases` (`a2kay-sf3n` folded `test-unit`/`test-usecases` into `test-fast`'s
      arguments); `just test` runs both. No folder move: unit tests reach their domain folders with
      the code (ADR 0045).
- [ ] 2.14 A lock (`flock`) around `just test`/`test-fast` so parallel sessions queue instead of
      stacking.

## 3. Implement steps and un-pend, domain by domain

Each domain is done when its scenarios pass, no `@pending` is left in it, and `just check` is
green. Order: by bugs caught per hour.

- [ ] 3.1 `entities/`
- [ ] 3.2 `index/`
- [ ] 3.3 `surface/`
- [ ] 3.4 `attachments/`
- [ ] 3.5 `history/`
- [ ] 3.6 `jobs/` (after 2.3)
- [ ] 3.7 `owner/` (after 2.1, 2.4)

## 3b. Prune the unit tests a domain's scenarios now cover

Runs per domain, after that domain's scenarios pass (3.x). Scenarios first, so no behaviour loses
its test in between.

- [ ] 3b.1 Diff-scoped mutation run (mutmut) over the domain's modules: a baseline of surviving
      mutants with the full suite.
- [ ] 3b.2 Delete or merge router/service tests that assert what a scenario asserts. Start with the
      8 known duplicate clusters (research `testing-strategy.md` §4.2). Keep a test only if
      removing it lets a mutant survive.
- [ ] 3b.3 Re-run mutation: the surviving set must not grow. Record tests and seconds removed.
- [x] 3b.4 ~~Pure-logic unit tests stay.~~ Rule dropped (owner, 2026-10-10): a pure test goes when
      mutation proves it redundant, like any other, except the path-shape tables of design.md
      §3a-revised item 3 (the `refused()` tables in `tests/services/test_history.py`), where a new
      kind of path name gets its row.

## 4. Working agreement

- [x] 4.1 Reword AGENTS.md "Tests-first": map a scenario to a test at the highest level that can
      observe it; a workflow bug's regression test is a scenario in its goal's feature.
- [ ] 4.2 `openspec validate use-case-layer --strict`; `just check` green.
