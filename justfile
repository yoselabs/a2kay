# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
#
# The runner is just (the shelf's ADR 0023): pinned as the `rust-just` dev dependency, run as
# `uv run just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
#
# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
# Anything that needs a command's output lives inside a recipe line or a shebang recipe.

set shell := ["bash", "-euo", "pipefail", "-c"]

# The gate leaves two layers out: `model` (real weights, `just test-model`) and `slow` (over 3.5 s
# for a stated reason, `just test-slow`). The models are fake everywhere else, a2kay children
# included (`A2KAY_FAKE_MODELS`, `tests/conftest.py`), so the gate needs no download.
gate_marks := '-m "not model and not slow"'
embed_model_dir := "models--ggml-org--embeddinggemma-300M-GGUF"

# One image per checkout, so parallel worktrees never run each other's code. Override the volume
# prefix to keep another worktree's mutmut trees apart: `PRUNE_VOLUMES=a2kay-prune-x just prune jobs`.
test_image := env("TEST_IMAGE", "a2kay-test-" + file_name(justfile_directory()))
prune_volumes := env("PRUNE_VOLUMES", "a2kay-prune")

# The `model` tests read the host's model cache, read-only (the image runs offline).
hf_cache := if path_exists(env("HF_HOME", "/nonexistent")) == "true" { env("HF_HOME") } else if path_exists(home_directory() / ".cache/huggingface") == "true" { home_directory() / ".cache/huggingface" } else { "" }
test_run := "docker run --rm" + if hf_cache != "" { " -v " + hf_cache + ":/root/.cache/huggingface:ro" } else { "" }
shelf_clone := if path_exists(env("SHELF_HOME", "/nonexistent")) == "true" { env("SHELF_HOME") } else if path_exists(justfile_directory() / "../shelf") == "true" { justfile_directory() / "../shelf" } else if path_exists(home_directory() / "Workspaces/shelf") == "true" { home_directory() / "Workspaces/shelf" } else { "" }

# The queue: at most CONTAINER_SLOTS (default 2) of the heavy container jobs below run at once on
# this machine, image build included; the rest wait and say so. A slot is a kernel lock under
# ~/.cache/a2kay/, released when its holder dies (`scripts/container_slot.py`). In CI and inside a
# container there is no queue.
queue := if env("CI", "") != "" { "" } else if path_exists("/.dockerenv") == "true" { "" } else { "python3 scripts/container_slot.py --slots " + env("CONTAINER_SLOTS", "2") + " --" }

# Definition of Done -- the full gate across the whole codebase, no carve-outs.
# The shelf's gate (`guard preset blueprint lint typecheck spell deps test`) plus a2kay's own
# `archlint` and the real-model layer. Fast, deterministic tools first; tests last.
# `just check` runs inside the container when Docker answers and the shelf clone is found: the
# macOS host scans every process start, so the same gate takes ~5x longer there (64 s against
# ~340 s, 2026-10-10). In CI (`CI` set) or inside a container it runs in place.
# `A2KAY_HOST_CHECK=1 just check`, or `just check-host`, forces the host.
[group('gate')]
check: beads-lint secrets images scripts (gate "check-host")

# Every bead still to be started (open or blocked) carries its acceptance criteria: criteria are what make a bead
# ready (owner, 2026-10-10); claimed work is past that gate and a deferred idea may stay unfinished. Runs on the
# host, before the container: bd's database lives in this clone (CI bootstraps it from refs/dolt/data first).
[group('gate')]
beads-lint:
    #!/usr/bin/env bash
    set -euo pipefail
    [ -d .beads ] || exit 0
    command -v bd >/dev/null || { echo "beads-lint: bd is not installed -- run just tools" >&2; exit 2; }
    # A clone with no (or an uninitialized) database lints 0 beads and exits 0; that is no pass (shelf-9g7).
    if ! out=$(BD_DISABLE_METRICS=1 bd list --limit 1 --json 2>&1); then
        echo "beads-lint: bd's database does not answer in this clone -- run bd bootstrap" >&2
        case "$out" in *"not initialized"*) echo "  (bootstrap calls an uninitialized one 'nothing to do': mv .beads/embeddeddolt .beads/embeddeddolt.broken first)" >&2;; esac
        exit 1
    fi
    rc=0
    for status in open blocked; do BD_DISABLE_METRICS=1 bd lint --status "$status" || rc=1; done
    exit "$rc"

# No secret in the history (gitleaks, pinned in mise.toml; each false positive's reason is in .gitleaks.toml).
[group('gate')]
secrets:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v gitleaks >/dev/null || { echo "secrets: gitleaks is not installed -- run just tools" >&2; exit 2; }
    gitleaks git --no-banner --redact --log-level warn .

# Every Dockerfile passes hadolint (each ignored rule's reason is in .hadolint.yaml), is dockerfmt-formatted, and pulls
# every image by digest (tools/check_dockerfile_pins.py, a blueprint recipe; `shelf` and `head` are build contexts).
# Tools pinned in mise.toml. On the host, beside secrets: the test image has none of them.
[group('gate')]
images:
    #!/usr/bin/env bash
    set -euo pipefail
    for tool in hadolint dockerfmt; do
        command -v "$tool" >/dev/null || { echo "images: $tool is not installed -- run just tools" >&2; exit 2; }
    done
    files() { git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | grep -zv '\.dockerignore$'; }
    files | xargs -0 -r hadolint
    files | xargs -0 -r -n1 dockerfmt --check -n
    files | xargs -0 -r python3 -I tools/check_dockerfile_pins.py --context shelf --context head

# Every tracked shell script passes shellcheck (pinned in mise.toml) at its default severity; a disable is inline,
# with its reason. On the host, beside images.
[group('gate')]
scripts:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v shellcheck >/dev/null || { echo "scripts: shellcheck is not installed -- run just tools" >&2; exit 2; }
    git ls-files -z '*.sh' | xargs -0 -r shellcheck

# The dispatch sits in its own private recipe so `check` stays a plain dependency edge for the
# graph reader.
[private]
gate target:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -z "${CI:-}" ] && [ -z "${A2KAY_HOST_CHECK:-}" ] && [ ! -f /.dockerenv ] && [ -n "{{ shelf_clone }}" ] && docker info >/dev/null 2>&1; then
        {{ just_executable() }} check-container
    else
        {{ just_executable() }} {{ target }}
    fi

# The steps run at once (`steps`, copied from the shelf); the real-model layer runs after them, alone:
# it and `test` each take every core.
[group('gate')]
check-host: (steps "guard" "preset" "blueprint" "lint" "typecheck" "archlint" "spell" "deps" "test") test-model

# Runs the gate's steps at once, each into its own log, then prints one timing line (a step over its budget is
# marked) and the log of every step that failed. Each name is a recipe, so the gate graph still reads the edges.
# Budgets, in seconds: GATE_STEP_BUDGET (default 60) per step, GATE_BUDGET (default 180) for the whole gate. The
# gate runs several times within one feature, so a slow step is a cost to see and fix, not to wait out.
[private]
steps +names:
    #!/usr/bin/env bash
    set -uo pipefail
    step_budget=${GATE_STEP_BUDGET:-60}; gate_budget=${GATE_BUDGET:-180}
    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
    SECONDS=0
    echo "gate: {{ names }} (in parallel)" >&2
    for n in {{ names }}; do
        ( SECONDS=0; {{ just_executable() }} "$n" > "$dir/$n.log" 2>&1; echo "$? $SECONDS" > "$dir/$n.rc" ) &
    done
    wait
    total=$SECONDS; failed=(); line=()
    for n in {{ names }}; do
        read -r rc took < "$dir/$n.rc"
        mark=""; [ "$took" -gt $step_budget ] && mark=" ⚠ over ${step_budget}s"
        [ "$rc" -eq 0 ] || { failed+=("$n"); mark="$mark ✗"; }
        line+=("$n ${took}s$mark")
    done
    for n in "${failed[@]}"; do echo "--- $n" >&2; cat "$dir/$n.log" >&2; done
    summary=$(printf '%s · ' "${line[@]}"); echo "gate: ${summary% · } -- total ${total}s" >&2
    [ "$total" -gt $gate_budget ] && echo "gate: ⚠ ${total}s is over the ${gate_budget}s gate budget: find the slow step above" >&2
    [ "${#failed[@]}" -eq 0 ] || { echo "gate: failed: ${failed[*]}" >&2; exit 1; }

# Every gate except the test suite: the fast half of `check`, for iterating. Done is still `check`.
check-fast: guard preset lint typecheck archlint spell deps

bootstrap:
    uv sync

dev: bootstrap

# The pinned tools (mise.toml, locked by mise.lock; the shelf's ADR 0024). The user's own config is
# left out: its unlocked tools (`latest`) would make `--locked` refuse the whole install.
tools:
    mise trust --yes .
    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked

# The suite plus the coverage floor, which guards against REGRESSION -- set below the
# current 94%, not at it, so a legitimate refactor is not blocked by a percentage point.
# Runs across every core (pytest-xdist); coverage measures each worker through its own
# subprocess patch (`[tool.coverage.run]`) and `combine` merges them. `--dist loadgroup` keeps
# each `xdist_group` on one worker: the cold-vault contracts (`tests/contracts/`) then build one
# vault and load the embedding model once, not once per worker. Coverage via
# `coverage run -m pytest` (NOT the pytest-cov plugin: it breaks duckdb's lazy C-extension import).
# The gate runs every scenario on real git (`A2KAY_USECASES_GIT=1`), as production does.
[group('gate')]
test:
    rm -f .coverage .coverage.*
    A2KAY_USECASES_GIT=1 COVERAGE_CORE=sysmon uv run coverage run -m pytest -n auto --dist loadgroup -q -p no:cov {{ gate_marks }}
    uv run coverage combine -q
    uv run coverage report --fail-under=90

# The inner loop: the same run without coverage. Iterate here; finish on `just check`.
test-fast:
    A2KAY_USECASES_GIT=1 uv run pytest -n auto --dist loadgroup -q -p no:cov {{ gate_marks }}

# The real-model layer: every `model` test, the cold-vault contracts' text questions
# (`tests/contracts/_cases.py`) among them, on the embedding model in the Hugging Face cache.
# Where that cache is missing (cloud, CI) it is skipped, and says so: a skip that prints nothing
# reads as a pass.
[group('gate')]
test-model:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -n "{{ hf_cache }}" ] && [ -d "{{ hf_cache }}/hub/{{ embed_model_dir }}" ]; then
        uv run pytest -n auto --dist loadgroup -q -p no:cov -m model
    else
        echo "test-model: SKIPPED -- {{ embed_model_dir }} is not in the Hugging Face cache; the real-model layer did not run"
    fi

# The long-running tests (`slow`): each says why it takes over 3.5 s. Outside the gate; run it
# when you touch what they cover. An empty layer (pytest exit 5) is not a failure.
test-slow:
    #!/usr/bin/env bash
    set -uo pipefail
    A2KAY_USECASES_GIT=1 uv run pytest -n auto --dist loadgroup -q -p no:cov -m slow
    rc=$?
    if [ $rc -eq 5 ]; then echo "test-slow: no test is marked slow"; rc=0; fi
    exit $rc

# The use-case scenarios only (`tests/usecases/`, ADR 0047), for iterating: plain vaults whose
# history records each commit instead of running git, so every write still passes the
# refuse-list; the `history` domain and `@git` scenarios on real git. `@pending` scenarios are
# collected and skipped; a single feature runs faster with `-n0`.
test-usecases:
    uv run pytest tests/usecases -q -p no:cov -n 8 --dist loadgroup {{ gate_marks }}

# Every scenario on real git (`A2KAY_USECASES_GIT=1`), as `just check` runs them.
test-usecases-git:
    A2KAY_USECASES_GIT=1 uv run pytest tests/usecases -q -p no:cov -n 8 --dist loadgroup {{ gate_marks }}

# Everything except the use-case scenarios.
test-unit:
    uv run pytest -n auto --dist loadgroup -q -p no:cov --ignore=tests/usecases {{ gate_marks }}

# The same gates in a Linux container (OrbStack or any Docker). On the macOS host every process and
# file is scanned, which makes the suite and mutation runs 12-17x slower (research
# `test-pruning-method.md` §1). The code is copied into the image (`scripts/prune/test.Dockerfile`),
# never bind-mounted: a bind mount brings the slow path back. A code change rebuilds only the last
# layer. The shelf clone goes in as a second build context, for `guard`, `preset` and `blueprint`
# (and any shelf package on a local path); the committed pyproject.toml as a third, for `guard`.
test-image:
    @test -n "{{ shelf_clone }}" || { echo "test-image: shelf clone not found (set SHELF_HOME)" >&2; exit 2; }
    @mkdir -p .prune/head && git show HEAD:pyproject.toml > .prune/head/pyproject.toml
    docker build -q -f scripts/prune/test.Dockerfile --build-context shelf={{ shelf_clone }} \
        --build-context head=.prune/head -t {{ test_image }} .

# `just check`, whole, inside the container.
check-container:
    {{ queue }} {{ just_executable() }} _check-container

[private]
_check-container: test-image
    {{ test_run }} {{ test_image }} just check-host

# `just test` (the suite with its coverage floor) inside the container.
test-container:
    {{ queue }} {{ just_executable() }} _test-container

[private]
_test-container: test-image
    {{ test_run }} {{ test_image }} just test

# Which unit tests of one domain mutation proves redundant (research `test-pruning-method.md` §3.3):
# `just prune jobs`. mutmut's trees stay in named volumes, one per domain and stage, so a repeat
# re-runs only what changed; the report lands in `.prune/<domain>/`. It edits no test.
# `just prune jobs full` mutates every line any test covers in the domain, not only the candidates'
# lines, and lists the surviving mutants by function and the owned tests that catch nothing
# (`.prune/<domain>-full/`).
prune domain full="":
    {{ queue }} {{ just_executable() }} _prune {{ quote(domain) }} {{ quote(full) }}

[private]
_prune domain full="": test-image
    @mkdir -p .prune
    docker run --rm -v {{ prune_volumes }}-ctx:/state/ctx -v {{ prune_volumes }}-{{ domain }}-a:/state/a \
        -v {{ prune_volumes }}-{{ domain }}-b:/state/b -v {{ justfile_directory() }}/.prune:/out \
        {{ test_image }} python scripts/prune/run.py --domain {{ quote(domain) }} {{ if full != "" { "--full" } else { "" } }}

# Which function each unit test aims at (its act target: the last src call in its body), ranked by
# tests per function, with fan-out and complexity (research `test-merge-and-complexity.md` §2). The
# coverage contexts are `just prune`'s, in the same volume, so a run after either one is cached.
# Output: `.lineage/index.json` and `.lineage/ranking.md`, generated and never committed.
lineage: test-image
    @mkdir -p .lineage
    {{ queue }} docker run --rm -v {{ prune_volumes }}-ctx:/state/ctx -v {{ justfile_directory() }}/.lineage:/out \
        -e LINEAGE_REV=$(git rev-parse HEAD) -e LINEAGE_DIRTY=$(git status --porcelain -- src tests | wc -l | tr -d ' ') \
        {{ test_image }} python scripts/lineage/build.py

# Every function changed against `git merge-base main HEAD` (the working tree included): complexity,
# branches, statements, fan-out and IO kinds before and after, and its tests from the last
# `just lineage`. Host, ~2 s. It reports and never fails: as a gate it would have stopped 7 of
# the 16 src commits among the last 30 (research §4 addendum). `just change-report <ref>` compares
# to another ref.
change-report base="":
    uv run python scripts/lineage/check.py {{ if base != "" { "--base " + quote(base) } else { "" } }}

# The same run as `test`, scoped to the two layers worth reading a report about, with no floor.
# `just test` is the gate; this is for looking.
cov:
    rm -f .coverage .coverage.*
    uv run coverage run --source=src/a2kay/routers,src/a2kay/services -m pytest -n auto --dist loadgroup -q -p no:cov
    uv run coverage combine -q
    uv run coverage report

[group('gate')]
lint:
    uv run ruff check src tests
    uv run ruff format --check src tests

format:
    uv run ruff format src tests
    uv run ruff check --fix src tests

[group('gate')]
typecheck:
    uv run pyrefly check src tests

# Architectural layering lint (import-linter). Enforces a2kay's own import layering
# in `pyproject.toml` `[tool.importlinter]`: core & routers never import the
# composition root, and core stays below the verb surface. Config-driven, so no
# inline suppressions needed.
[group('gate')]
archlint:
    uv run lint-imports

# Ranking quality of `find(text=...)`: nDCG@10, Recall@20, MRR and latency per query
# category over a fictional bilingual vault (`tests/retrieval_eval/`). Warm: it embeds
# every chunk first, so it loads the embedding model (~1 min). Not part of `check` --
# only its 5-query cold smoke test is. Report: `.eval/retrieval/report.{md,json}`;
# the committed baseline is `docs/research/retrieval-eval-baseline.md`.
eval-retrieval:
    uv run python -m tests.retrieval_eval --out-dir .eval/retrieval

clean:
    rm -rf .pytest_cache .ruff_cache .pyrefly_cache .coverage htmlcov dist build
    find . -type d -name __pycache__ -prune -exec rm -rf {} +

# app -- build the dev macOS menu-bar bundle (dist/a2kay.app + .dmg).
#
# A thin-launcher .app that shells out to THIS uv-managed checkout (rumps via the
# `desktop` extra). Ad-hoc signed, NOT notarized -- a dev artifact, not a store build.
# Recipients need the checkout + uv, and right-click -> Open once (Gatekeeper).
#
# A .app launches with cwd=/, so the vault to serve is baked in. Defaults to this
# checkout; point it at a real vault with:  just app /path/to/a2kay-vault
app vault="":
    packaging/macos/build_app.sh --dmg {{ if vault != "" { "--vault " + quote(vault) } else { "" } }}

# fixture-vault -- an isolated, WRITABLE copy of a real vault for safe testing.
#
# The sunset/owner-bridge work must be exercised against realistically-shaped data,
# but the real vault is single-owner (the owner lock) and read-only per AGENTS.md §2.
# This makes a throwaway copy of the vault markdown + `.a2kay/` portable config. The
# derived stores are NOT copied -- they live under config_root, not the vault, and
# rebuild cold on first serve (build_components runs index_vault on boot). Combined
# with a fresh cfg (config home) the fixture is doubly isolated: its own sidecars,
# its own lock, its own git history -- the real vault is never touched or contended.
#
#   just fixture-vault /path/to/real/vault [.fixtures/vault] [.fixtures/config]
fixture-vault src dest=".fixtures/vault" cfg=".fixtures/config":
    @test -d {{ quote(src / ".a2kay") }} || { echo "{{ src }} has no .a2kay/ -- not an a2kay vault"; exit 2; }
    @mkdir -p {{ quote(dest) }} {{ quote(cfg) }}
    rsync -a --delete --exclude '*.duckdb' --exclude '*.duckdb.wal' {{ quote(src + "/") }} {{ quote(dest + "/") }}
    @echo
    @echo "Fixture vault ready: {{ dest }}  (writable copy -- real vault untouched, sidecars excluded)"
    @echo "Serve it fully isolated (own sidecars + lock under {{ cfg }}):"
    @echo "  cd {{ dest }} && A2KAY_CONFIG_HOME={{ absolute_path(cfg) }} uv run python -m a2kay serve"
    @echo "Sidecars build cold from the copied markdown on first serve."

# The commit guard as a gate, not only a hook. Copied verbatim from the shelf: --committed reads
# HEAD, so an uncommitted local shelf path (co-development) passes. Exit 2 is never a pass.
[group('gate')]
guard:
    #!/usr/bin/env bash
    set -euo pipefail
    g=tools/hooks/forbid-local-shelf-source.py
    [ -f "$g" ] || g="${SHELF_HOME:-../shelf}/tools/hooks/forbid-local-shelf-source.py"
    [ -f "$g" ] || g="$HOME/Workspaces/shelf/tools/hooks/forbid-local-shelf-source.py"
    if [ -f "$g" ]; then python3 "$g" --committed
    else echo "guard: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi

# Typos across code, docstrings, specs and docs. Config (skips + the words we mean on
# purpose) is `[tool.codespell]`.
[group('gate')]
spell:
    uv run codespell src tests docs openspec README.md AGENTS.md CLAUDE.md CONTEXT.md justfile

# Dependency hygiene. First, uv.lock must match pyproject.toml: `uv run` and `uv sync --frozen`
# never notice a stale lock. The test image sets UV_FROZEN (which skips the check) and
# UV_NO_SOURCES (which hides the shelf git sources the lock names), so both are unset for it.
# Then deptry: declared-but-unused, used-but-undeclared, and used-via-transitive. The shelf runs it
# per package; a2kay is one package, so it runs once over `src`. --known-first-party silences the
# src-layout self-import DEP003 noise.
[group('gate')]
deps:
    env -u UV_FROZEN -u UV_NO_SOURCES uv lock --check
    uv run deptry src --known-first-party a2kay

# The linter preset, as a gate. Copied verbatim from the shelf: it resolves the shelf
# clone itself, and fails on any difference from the shared preset not declared, with a
# reason, in `[tool.shelf-preset]`. Exit 2 (not found) is never a pass.
[group('gate')]
preset:
    #!/usr/bin/env bash
    set -euo pipefail
    g=tools/preset_drift.py
    [ -f "$g" ] || g="${SHELF_HOME:-../shelf}/tools/preset_drift.py"
    [ -f "$g" ] || g="$HOME/Workspaces/shelf/tools/preset_drift.py"
    if [ -f "$g" ]; then python3 "$g" --repo .
    else echo "preset: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi

# The shelf's blueprint, as a gate: re-checks the per-commit checkpoints that
# docs/blueprint/ reports. Copied verbatim from the shelf. Exit 2 is never a pass.
[group('gate')]
blueprint:
    #!/usr/bin/env bash
    set -euo pipefail
    s=packages/blueprint/src
    [ -d "$s/blueprint" ] || s="${SHELF_HOME:-../shelf}/packages/blueprint/src"
    [ -d "$s/blueprint" ] || s="$HOME/Workspaces/shelf/packages/blueprint/src"
    if [ -d "$s/blueprint" ]; then PYTHONPATH="$s" python3 -m blueprint check --repo . --gate
    else echo "blueprint: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi
