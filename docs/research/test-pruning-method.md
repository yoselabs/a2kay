# Pruning the unit suite: a repeatable method

openspec `use-case-layer` §3b, second pass. `unit-prune-ledger.md` proved the deletion rule on the
`entities` domain. This note picks the tools, the order of the steps and the place to run them, so the
pass can be repeated on every domain and again later. Measurements were taken on a snapshot of
`HEAD` (`a3e3836`), copied out of the repo, with its own venv on the host and its own image in an
OrbStack container. The live worktree was not used: it carries uncommitted path overrides for shelf
packages. Nothing under `src/` or `tests/` was changed.

## Verdict

- **Run it in a Linux container, never on the macOS host.** The same mutmut job took 770 s on the host
  and 45 s in the container (17×). The host is not computing: Defender scans every process and file.
- **Keep mutmut 3.8.** Run the ledger's order: candidates first, the kept set second, only on what the
  candidates killed. One invocation per domain, results kept between passes.
- **Coverage contexts decide nothing; they only scope the work.** 89% of `tests/core` passes the
  coverage-subset test. Mutation is still the proof.
- **Expected time for the whole tree in the container: about 3–6 h for the first pass**, then
  minutes per pass, because mutmut re-runs only changed functions. On the host the same work is
  days.

## 1. Measurements

Load average is the host's (`uptime`), recorded before and after each run. The container's own load
stayed below 4. Another session was running mutation and test jobs on the host the whole time, so
the host numbers are the worst case, not the typical one. Each pair ran back to back.

### 1.1 One test file (`tests/services/search/test_find_fuzzy_tier.py`, 25 tests, `-n0`)

| run | wall | CPU (user+sys) | host load |
|---|---|---|---|
| host, first run (cold `.pyc`) | 47.8 s | 8.5 s | 7.8 |
| host, warm | 76.9 s | 8.6 s | 28 |
| host, warm | 101.3 s | 8.8 s | 47 |
| container, first run | 5.6 s | 5.3 s | 45 |
| container, warm | 3.0 s | 2.9 s | 45 |

- **The host waits.** CPU stays at ~8.6 s while wall time grows with load: 48 → 101 s. During the
  last run, Defender's two daemons used 340% CPU, more than anything else on the machine.
- **Both runs do the same work.** Each imported the same 548 modules, and neither imported torch: the
  suite stubs the reranker and the embedder (`tests/conftest.py`). The slowest test spends 8–22 s on
  the host and 1.1 s in the container on identical code.
- **sys time is the tell:** 4.2 s on the host against 0.3 s in the container.

### 1.2 mutmut 3.8 on one module (`services/search/fuzzy.py`, 169 mutants, `--max-children 8`)

| run | wall | CPU | throughput | host load | result |
|---|---|---|---|---|---|
| host | 770 s | 142 s | 0.37 mutants/s | 16–28 | 109 killed, 60 survived |
| container | 44–45 s | 88–92 s | 5.6–6.0 mutants/s | 15–18 | 109 killed, 60 survived |
| container, a later repeat | 70 s | 106 s | 3.3 mutants/s | 2 (VM) | same |

- Same mutants, same verdicts, **17× faster** in the container.
- The repeat shows run-to-run noise of about 1.5×. Treat the container numbers as a range.

### 1.3 Coverage with per-test contexts (`tests/usecases` + `tests/core`, `-n 8`, `-m "not model and not macos"`)

| run | wall | CPU | host load | tests |
|---|---|---|---|---|
| host | 379 s | 306 s | 24 | 623 passed, 6 xfailed |
| container | 32 s | 135 s | 1.4 (VM) | 623 passed, 4 xfailed, 2 failed |

Cost of coverage in the container (same selection):

| flags | wall | CPU |
|---|---|---|
| no coverage | 23.2 s | 81 s |
| `--cov` | 29.4 s | 129 s |
| `--cov --cov-context=test` | 31.3 s | 138 s |

- Contexts add 6% on top of coverage. One context run over the whole suite is cheap.
- The 2 container failures are the `test_jobs.py` overlay scenarios. They are `xfail` on the host and
  fail differently in Linux. They do not affect coverage of the other tests.
- **Coverage needs the C tracer.** The `sysmon` core does not support dynamic contexts
  ([coverage.py config][cov-config]). Do not set `COVERAGE_CORE=sysmon` for this run.

### 1.4 What coverage alone can decide

From the context run in 1.3, for the 409 test contexts of `tests/core`:

| verdict | tests | meaning |
|---|---|---|
| every line also covered by a scenario | 267 (65%) | candidate |
| every line covered by scenarios plus other unit tests | 95 (23%) | candidate |
| at least one line no other test reaches | 47 (11%) | keep, no mutation needed |

The ledger saw the same on the `entities` domain: 447 of 524 (85%) were candidates. **Coverage removes
about 10–15% of the work.** The rest has to come from running mutants cheaply.

### 1.5 Size of the whole job

- `src/a2kay` yields **26,876 mutants** with every line included (mutmut 3.8, 153 files):
  `services` 16,818, `core` 3,514, `routers` 1,503, `bootstrap` 1,384, and the rest under 750 each.
- The first pass's index domain was 1,788 mutants, so the whole tree is about 15 index-sized domains.
- One index domain took ~4 h on the host for 1,788 mutants (0.12 mutants/s).

### 1.6 Index domain in the container (the first pass's config, every line mutated)

The first pass's index config: 14 modules, `mutate_only_covered_lines = false`, the 40-path
selection with scenarios, `--max-children 12`. On the `HEAD` snapshot it yields **8,695 mutants**
(the 1,788 of the host pass came from a different config or tree state).

| elapsed | mutants done | killed | no tests | survived | timeout |
|---|---|---|---|---|---|
| stats pass | – | – | – | – | 32 s |
| 33 min | 4,812 | 3,066 | 229 | 1,503 | 14 |
| 53 min | 5,769 (66%) | 3,815 | 229 | 1,711 | 14 |

- The run was stopped at 53 min to free the machine. mutmut runs the cheapest mutants first, so the
  rate fell from ~2.4 to ~0.8 mutants/s. **Projected total: ~2–2.5 h**, about 1.0–1.2 mutants/s
  overall. That is ~10× the host pass per mutant.
- **31% of tested mutants survive everything.** Each survivor runs every selected test that reaches
  its function, scenarios included. Survivors, not kills, are the cost.

### 1.7 Things that did not help

| idea | measured | verdict |
|---|---|---|
| Run the fastest covering test first (a plugin that sorts by mutmut's recorded durations) | 70 s → 280 s wall on `fuzzy.py`, same verdicts | ❌ CPU stayed the same, so the extra time was waiting. Likely cause, not verified: a test that is fast when clean blocks under a mutant until its own timeout (the reranker tests wait up to 30 s on `release.wait`). A test's clean duration does not predict its cost under a mutant. |
| A kill matrix in one process (switch the mutant per test with mutmut's trampoline, re-run the item, no fork) | fail-fast: 147 s, same 109 kills. Full matrix: hung after 9 min on a futex in a worker thread | ❌ A mutant can leave a thread or an event loop stuck, and the next run inherits it. Per-mutant isolation is required. |
| Line-level test selection from coverage contexts instead of mutmut's function-level | on `fuzzy.py` the median line is reached by 19–20 of the 20 tests that reach its function | ❌ for small functions. Untested on the large router functions, where it could matter. |

## 2. Tools

| tool | version, last release | verdict | why |
|---|---|---|---|
| **mutmut** | 3.8.0, 2026-09 | ✅ | Already proven here. Mutants are switched at call time by a trampoline, so one `mutants/` tree serves every mutant. It records which tests reach each function (`tests_by_mangled_function_name`) and runs only those, with `-x` hard-coded (`runners/harness.py`). It keeps results between runs and re-runs only functions whose hash changed. It has `only_mutate`, `mutate_only_covered_lines`, `--max-children`, and `process_isolation = "forkserver"`. |
| **coverage.py dynamic contexts** (`--cov-context=test`) | 7.x | ✅ as a filter | Per-test lines for +6% time (1.3). It finds the tests that are certainly unique (11%). It cannot prove a test is redundant: covering a line is not checking it. |
| **pytest-gremlins** | 1.11.3, 2026-10 | ❌ (tried, see Tool trial 2026-10-10) | Newest of the lot. A pytest plugin with mutation switching, coverage-guided test selection, a content-hash cache, and xdist support ([docs][gremlins]). Its own benchmark against mutmut predates mutmut 3, by its own note. Tried: it records no killing test (the enabled executor reads only the exit code, with `-x`). |
| **cosmic-ray** | 8.7.0, 2026-08 | ❌ | Maintained, with a session database and distributed workers. Its tutorial runs the configured test command in full for every mutant ([intro][cr]); nothing in it selects tests per mutant. The gremlins comparison table claims cosmic-ray has coverage guidance, without detail. Whole-suite runs per mutant are the cost this job avoids. |
| **poodle** | 1.3.4, 2026-04 | ❌ (tried, see Tool trial 2026-10-10) | Maintained, with multi-threaded workers (`-w`). Its docs say nothing about selecting tests per mutant or reporting which tests kill a mutant, so it offers nothing mutmut lacks here. |
| **mutatest** | 3.1.0, 2022-02 | ❌ | Unmaintained since 2022. |
| **mutahunter** | 1.3.2, 2025-04 | ❌ (tried, see Tool trial 2026-10-10) | LLM-written mutants for any language. Tried: repeatable with a local model at temperature 0, but it crashed on most files, emitted no-op mutants and reports no per-test kills. |
| **pytest-testmon** | 2.2.0, 2025-12 | ❌ for pruning | It stores per-test fingerprints of the code blocks each test ran, to select tests after a change. Its granularity and format are built for selection, not for proving redundancy. Coverage contexts give the same "which test reaches what" with a documented API. |
| **Coverage-based reduction (greedy set cover, HGS)** | literature | ❌ as a proof, ✅ as a filter | Keeping coverage constant can lose much of the fault detection (Rothermel et al., ICSM 1998). Coverage by system-level tests is the weakest evidence: they leave many methods pseudo-tested ([Niedermayr et al., 2016][pseudo]). The scenarios here are exactly such tests. |
| **Mutation-based reduction** | literature | ✅ | Treating killed mutants as the requirement a reduced suite must keep is the method of [Shi et al., FSE 2014][shi]. This is the ledger's rule. |
| **Diff-based mutation (Google)** | practice | ✅ for the repeat | Google mutates only the lines a change touches, and drops mutant kinds that have historically been unproductive ([Petrović et al., TSE 2021][google]). Here that becomes mutmut's own function-hash cache: after the first pass, only changed functions are re-mutated. |
| **LLM-guided mutation (Meta ACH)** | practice | ✅ for ranking only | Meta uses an LLM to generate the mutants a concern cares about, and to filter equivalent ones ([Foster et al., FSE 2025][meta]). Here an LLM can rank candidate pairs ("these two tests assert the same thing"). It cannot replace the kill check. |

## 3. Method

### 3.1 Why coverage alone is not enough

- A test that covers a line may never check what that line computes. Scenarios reach most of the code
  and assert on few values, so "a scenario covers it" is the claim most likely to be false.
- Two unit tests can cover each other's lines. Both pass the subset test, and deleting both loses
  what each checks. Every deletion set must be checked as a whole (step 5 below).
- Mutation cannot see decorator arguments, pack YAML, or `if TYPE_CHECKING:` blocks. The ledger
  covered those with contract tests and scenarios; that remains a judgement, not a proof.

### 3.2 The order of the steps decides the cost

On `fuzzy.py`, 60 of 169 mutants (36%) survived everything. A surviving mutant runs every test that
reaches its function, because no test fails to stop it. Whichever test set runs on all mutants pays
that cost for every survivor.

- **Candidates first (the ledger's order) ✅.** The candidate unit tests run on every mutant of the
  lines they reach. They are fast, so survivors are cheap. The kept set (scenarios included) then runs
  only on K, the mutants the candidates killed. Most of K dies on the first kept test that reaches it,
  because `-x` stops there.
- **Kept set first ❌.** The scenarios would run in full on every mutant that survives everything:
  about a third of all mutants, each paying for every scenario that reaches its function.

### 3.3 The pipeline

```
0. image      build the test image once per lock change (deps layer); code is copied last
1. contexts   pytest --cov=a2kay --cov-context=test   (whole suite, -n auto)       ~2-4 min
2. filter     per domain: candidates = unit tests whose lines ⊆ scenarios ∪ other unit tests
              (ctx.py + subset.py from the first pass); the rest are kept, unproven
3. stage A    mutmut run: only_mutate = the domain's modules, mutate_only_covered_lines,
              selection = candidates only                                          → K = killed
4. stage B    mutmut run <K names>: selection = kept set (scenarios + non-candidates),
              candidates --deselect'ed                                             → L = K survivors
5. decide     a candidate is deletable unless it kills a mutant in L. For each m in L,
              MUTANT_UNDER_TEST=m pytest <each candidate>; keep a greedy set cover of L
6. verify     re-run stage B with exactly the tests to delete deselected; it must lose nothing
7. delete     edit tests/, run make check
```

Settings that matter:

- `process_isolation = "forkserver"`. The default forks every worker from the process that ran the
  stats pass, so workers inherit whatever it left behind (threads, sqlite handles, event loops). The
  ledger's "segfault" results, re-checked one at a time by hand, fit that. The forkserver keeps
  pytest out of the parent and is mutmut's own answer to fork-unsafe setups. Its cost was not
  measured here.
- `--max-children` = cores − 2 in the container. Mutants are independent.
- **Stage A and stage B need separate `mutants/` trees.** Changing `pytest_add_cli_args` or the test
  selection resets every cached result and re-runs the stats pass (`_apply_config_change_invalidation`
  in mutmut 3.8). Copy the generated tree per stage, as the ledger did, and keep each in its own
  named Docker volume between passes. Those volumes are the cache.
- Repeats: mutmut keeps a verdict while the function's hash is unchanged, so an unchanged function is
  not re-run. `use_git_change_detection = true` narrows it further but needs `.git` inside the
  container; an image built from `git archive` has none. Copy `.git` in, or leave it `false` and rely
  on the hashes.
- One mutmut invocation per domain and stage. Every invocation re-runs the stats pass over its whole
  selection first (8 s for one file, 32 s for the index domain, in the container), so ten small invocations cost ten
  stats passes.

### 3.4 An LLM step, where it fits

Use it before step 3, to choose what to try. Give it the candidate tests of one domain with the
scenarios that reach the same lines, and ask for groups that assert the same behaviour. The output is
the ordering and the cluster names the ledger built by hand. Mutation still decides each deletion.
It never deletes on its own say-so.

### 3.5 A script sketch (`make prune DOMAIN=index`)

```dockerfile
# scripts/prune/test.Dockerfile, build context = the repo
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git media-types time procps \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.10.12 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH HF_HUB_OFFLINE=1
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv export --frozen --no-emit-project --no-hashes --all-groups -o /tmp/req.txt \
 && grep -v -E '^(nvidia-|triton|torch==|llama-cpp-python)' /tmp/req.txt > /tmp/req2.txt \
 && uv venv /opt/venv --python /usr/local/bin/python3.12 \
 && uv pip install --no-deps -r /tmp/req2.txt \
 && uv pip install --no-deps "torch==2.12.0" --index-url https://download.pytorch.org/whl/cpu \
 && uv pip install mutmut==3.8.0
COPY . /app/
RUN uv pip install --no-deps -e /app
```

It needs its own ignore file (`test.Dockerfile.dockerignore`: `.venv`, `__pycache__`, `mutants`),
because the shipped `.dockerignore` drops `tests/`. It works only on a tree whose shelf sources are
git tags, not local paths. Torch's version must follow `uv.lock`.

The stage-A `[tool.mutmut]` section used for `fuzzy.py`, written into the container's copy of
`pyproject.toml`:

```toml
[tool.mutmut]
source_paths = ["src"]
only_mutate = ["src/a2kay/services/search/fuzzy.py"]
mutate_only_covered_lines = true
use_git_change_detection = false
track_dependencies = false
also_copy = ["README.md", "docs/", "AGENTS.md", "CLAUDE.md", "openspec/"]
pytest_add_cli_args = ["-n", "0", "-p", "no:cov", "-p", "no:cacheprovider", "-p", "no:randomly",
  "-m", "not git and not subprocess and not net and not model and not slow and not macos"]
pytest_add_cli_args_test_selection = ["tests/services/search/test_find_fuzzy_tier.py"]
```

For stage A, the selection is the domain's candidate tests. For stage B it is the kept set, with each
candidate as a `--deselect` in `pytest_add_cli_args`, and `mutmut run <names in K>`.

```make
PRUNE_IMAGE := a2kay-prune
prune-image:
	docker build -f scripts/prune/test.Dockerfile -t $(PRUNE_IMAGE) .
prune: prune-image
	docker run --rm -v a2kay-prune-$(DOMAIN):/state $(PRUNE_IMAGE) \
	    python scripts/prune/run.py --domain $(DOMAIN)
```

`scripts/prune/run.py` does steps 1–6 for one domain and keeps one `mutants/` tree per stage under `/state`. It writes the `[tool.mutmut]` section into the
container's copy of `pyproject.toml` (never the repo's), runs stage A and stage B, and prints the
deletion list with the mutants each kept test alone kills, in the ledger's table format.

Notes on the image:

- Without `media-types`, `mimetypes` returns `None` for `.xlsx` (prep §10).
- Dropping `nvidia-*`, `triton` and `llama-cpp-python` avoids ~4 GB of CUDA wheels and a llama.cpp
  build. No test outside the `model` mark needs them: the suite stubs the embedder and the reranker.
- Code is the last layer. A rebuild after a code change took a few seconds.

## 4. Expected time and size

| | host | container |
|---|---|---|
| contexts, whole suite | ~6–8 min (prep §8 plus 9% for coverage) | ~2–4 min (prep §10, plus 26%) |
| index domain, every line, scenarios in the selection (one stage) | ~4 h for 1,788 mutants | ~2–2.5 h for 8,695 (projected from 66%) |
| whole tree, one stage as above | days | ~6–7 h (26,876 at ~1.1/s) |
| whole tree, first pass, two stages (3.3) | days | **~3–6 h** |
| a repeat after normal work | hours | minutes: only changed functions |

How the two-stage estimate is built:

- Stage A runs only candidate unit tests, which are fast, so survivors are cheap. On `fuzzy.py` that
  rate was 3–6 mutants/s with 8 children. Router-heavy domains run nearer the index rate, ~1/s.
  Covered-only leaves at most 26,876 mutants: about 1.5–5 h.
- Stage B runs only on K, about 55% of mutants in the ledger (2,638 of 4,678). Most die on the first
  kept test that reaches them, so it adds roughly 30–60 min.
- Not measured end to end. Run one domain both ways before trusting the range.

**Size of the cut.** The first pass deleted 57 of 401 tests (14%) in the files it touched, plus two
merges, and kept 4 of 61 candidates after mutation. Those files were chosen because they held known
duplicates, so 14% is an upper bound per file and lower across the whole suite. Expect roughly
5–10% of the ~3,300 unit tests (150–330 tests), mostly router and store pairs twinned by a scenario.
The time saved follows the tests deleted, not the count: the first pass saved 9.6 s of 65.7 s.

## 5. What this gives up against full mutation of everything

- Mutants on lines no candidate reaches are never generated. That is sound: a deleted test cannot have
  been the only one to kill them.
- The kept set is checked only on K. A gap in the kept tests that existed before the pass is not
  reported. This pass is about deleting safely, not about finding weak tests.
- mutmut's operator set is what "a fault" means here. Faults it cannot express (decorator arguments,
  YAML, the order of side effects across processes) are covered by judgement, as in the ledger.
- Tests that run only outside the container (`macos`, the launchd tests) stay out of the proof. Mark
  them as kept.

## Tool trial 2026-10-10

pytest-gremlins, poodle and mutahunter, each run on the `attachments` domain against the baseline, `make prune
DOMAIN=attachments` (`.prune/attachments/`). Setup, the same for every tool:

- **Image.** The test image plus the three tools, in an image of its own; mutahunter in a venv of its own. Run in
  the OrbStack container, never on the host. Another job used the same VM during the poodle and mutahunter
  runs, so treat the wall times as a range.
- **Code.** The four modules the baseline mutated: `core/attachments.py`, `services/files/attachments.py`,
  `services/projection.py`, `bootstrap/jobs/project_attachment.py`. The other five domain modules had no line
  that a candidate covers.
- **Tests.** The baseline's 41 candidate tests (`candidates.txt`), with the test files restored to the commit
  the baseline ran on. Excluded marks: `model`, `macos`, `slow`.
- **Scope difference.** The baseline mutates only lines that candidates cover (56 lines). All three tools
  mutate whole files. So most of their survivors are on lines no candidate reaches: such a survivor means "not
  reached", not "reached and unchecked". Their verdicts are compared with the baseline line by line, on the
  56 baseline lines.

| tool | version | time (container) | mutants | matches baseline | per-test attribution | useless-test list | survivor list | repeatable | verdict |
|---|---|---|---|---|---|---|---|---|---|
| **run.py + mutmut** (baseline) | mutmut 3.8.0 | 26 s for stage A (174 s for the whole pass, 48 s of it contexts) | 211; covered lines only; 162 killed | n/a | ✅ Stage A runs without `-x`, so every killing candidate is recorded for each mutant | ✅ the deletable list | ✅ per mangled function name | ✅ deterministic, cached | ✅ keep |
| **pytest-gremlins** | 1.11.3 (2026-10-08) | 127–165 s with 8 workers; 636 s serial | 135 (5 operator families); 25 zapped | ✅ where both mutate. It covers 20 of the 56 lines with 27 mutants (mutmut: 122 on those lines); 23 zapped. The 4 survivors are on lines where mutmut also has survivors. 106 of its 110 survivors are on lines no candidate covers | ❌ `killing_test` is the literal `"unknown"`. The only enabled executor runs a subprocess with `-x` and reads the exit code. The fork and inprocess executors would fill it, but they are disabled pending upstream issue #532. `selected_tests` (coverage) is listed per gremlin; kills per test are not | ❌ | ✅ file, line and operator; no function name | ✅ 3 runs, 0 verdicts differ | ❌ it cannot prove a test redundant; on the same lines it makes about 1/4.5 of mutmut's mutants |
| **poodle** | 1.3.4 (2026-04) | 440 s alone, 578 s under load; 8 workers | 574 (11 mutators; 198 are string mutations); 102 found | ✅ mostly. It covers 42 of the 56 lines with 103 mutants (mutmut: 210 on those lines); 81 found. 4 are not found on lines where every mutmut mutant was killed (different operators). 446 of its 472 survivors are on lines no candidate covers | ❌ The trial result holds the exit code only (`found`, reason). Each mutant runs the whole test command with `-x`; nothing selects tests | ❌ | ✅ unified diff per mutant; no function name | ✅ the same 472 survivors twice. A timeout counts as **not found**, and run 1 had 4 timeouts under load: the wrong direction for a deletion proof | ❌ slowest, and no attribution |
| **mutahunter** | 1.3.2 (2025-04; no release since) | 250–280 s (qwen2.5:7b); 554 s (phi4 14.7B); serial | 15 generated with qwen, 26 with phi4, for 4 files | ❌ not comparable. qwen2.5:7b: 1 real kill. Its 3 "survivors" are no-ops: the mutated line equals the original, plus a comment. 1 syntax error. phi4: 8 killed, 9 survived, 4 syntax errors | ❌ It swaps the source file in place, runs the test command and reads the exit code | ❌ | ✅ by function, in the LLM's YAML. The verdicts sit only in `debug.log`, matched by order | ✅ with the same local model at temperature 0: the same 15 mutants and verdicts twice. A different model gives different mutants | ❌ it crashed on 5 of 8 file runs (below) and produced too few mutants to prove anything |

**Why mutahunter crashed.** Two failures, both in mutahunter itself:

- A mutant that breaks indentation still passes its tree-sitter syntax check, then fails pytest with exit code 4.
  The handler for that case increments an attribute that was never set (`unexpected_test_error_mutants`).
  The `AttributeError` aborts the whole file.
- The model's YAML did not parse after its 2 retries, so the file got 0 mutants.

**Cost of mutahunter.** No hosted-model API key was configured, so it ran offline on a local Ollama (0.34.4)
at $0. Mutahunter logs no token counts. An estimate: one call per file sends the numbered source plus about 1k
tokens of prompt, which is about 13k input tokens for these 4 files (37 KB of source). The output was a few
hundred tokens per file. At gpt-4o-mini prices that is under $0.01 a run. The cost is not the problem: what
it produces is.

**Verdict.**

- **None of the three replaces run.py.** Pruning needs one output: every test that kills each mutant. Only
  run.py's stage A produces it. pytest-gremlins and poodle stop at the first failure, and the per-mutant test
  name is missing from their results.
- **None is worth adding next to run.py either.** Their only extra output is a survivor list over whole files,
  which tells you what no test reaches. Coverage already gives that. On the lines both tools mutate, mutmut
  generates more mutants and agrees with them.
- **pytest-gremlins is the one to recheck.** Its data model has a `killing_test` field, and upstream #532 would
  enable the executors that fill it. Even then it records a single killer (`-x`), not the full set run.py needs.
- **mutahunter stays ❌.** It is repeatable, so non-repeatability was the wrong reason. The reasons that hold:
  it crashed on most files, it emits no-op mutants, and it has had no release since 2025-04.

## Sources

- mutmut 3.8.0 source: `configuration.py` (config keys, `ProcessIsolation`), `runners/harness.py`
  (`-x`, the stats collector), `mutation/trampoline.py` (the mutant switched at call time).
- [coverage.py configuration][cov-config]: the sysmon core does not support dynamic contexts.
- [pytest-gremlins docs][gremlins]; PyPI release history of every tool in §2.
- Rothermel, Harrold, Ostrin, Hong. An empirical study of the effects of minimization on the fault
  detection capabilities of test suites. ICSM 1998, pp. 34–43.
- [Shi, Gyori, Gligoric, Zaytsev, Marinov. Balancing trade-offs in test-suite reduction. FSE 2014][shi].
- [Niedermayr, Juergens, Wagner. Will my tests tell me if I break this code? CSED 2016][pseudo].
- [Petrović, Ivanković, Fraser, Just. Practical mutation testing at scale: a view from Google. TSE 2021][google].
- [Foster et al. Mutation-guided LLM-based test generation at Meta. FSE 2025][meta].
- `unit-prune-ledger.md` (first pass), `usecase-test-prep.md` §8–§11 (suite cost, container run).

[cov-config]: https://coverage.readthedocs.io/en/latest/config.html
[gremlins]: https://pytest-gremlins.readthedocs.io/en/latest/guide/comparison/
[shi]: https://mir.cs.illinois.edu/gyori/pubs/fse14reduction.pdf
[pseudo]: https://arxiv.org/abs/1611.07163
[google]: https://arxiv.org/abs/2102.11378
[meta]: https://arxiv.org/abs/2501.12862
[cr]: https://cosmic-ray.readthedocs.io/en/latest/tutorials/intro/index.html
