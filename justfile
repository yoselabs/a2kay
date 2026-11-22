set allow-duplicate-recipes

# The gate's common recipes (check, steps, guard, preset, blueprint, secrets, beads-lint, ...) are rendered into .blueprint/ by `uv run blueprint render`;
# a recipe defined below replaces the rendered one of the same name.
import '.blueprint/base.just'
import '.blueprint/python.just'
import '.blueprint/shell.just'

# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
#
# The runner is just (the shelf's ADR 0023): pinned as the `rust-just` dev dependency, run as
# `uv run just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
#
# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
# Anything that needs a command's output lives inside a recipe line or a shebang recipe.

set shell := ["bash", "-euo", "pipefail", "-c"]

# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `just test-slow`). The
# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `tests/conftest.py`),
# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).
gate_marks := '-m "not slow"'
# What `just prune` adds to the project's environment for its run (the versions the mutants were proven on).
prune_with := "--with mutmut==3.8.0 --with 'libcst>=1.9' --with 'setproctitle>=1.3.7' --with 'textual>=1'"

# a2kay's own gate steps, run after the base's parallel ones (`check`, rendered into .blueprint/base.just). The UI's go through
# the base's `steps`, so each skips when none of its declared inputs (gate-inputs.toml) changed.
[private]
check-extra: images archlint contract-check (steps "ui-lint" "ui-arch" "ui-test" "ui-css-check" "ui-types")

# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
[group('gate')]
contract:
    uv run python scripts/contract.py

# The gate's drift check: exit 1, naming the files, when the committed `contract/` differs from what the code builds.
[group('gate')]
contract-check:
    uv run python scripts/contract.py --check

# Every tracked Dockerfile: each image it pulls is pinned by digest (tools/check_dockerfile_pins.py, a blueprint
# recipe the repo owns), hadolint (pinned in mise.toml) passes it at the default threshold, each ignored rule's
# reason in .hadolint.yaml, and dockerfmt (pinned in mise.toml) finds it formatted: `dockerfmt -w -n <file>` rewrites
# it. dockerfmt runs once per file: a file it cannot read stops the whole call. The digests are bumped by hand. Every tracked compose file: dclint (pinned in mise.toml) with --max-warnings 0 (its exit
# code is 0 on warnings without it), each disabled rule's reason in .dclintrc; yamlfmt (pinned in mise.toml, its
# config .yamlfmt.yaml) finds it formatted: `yamlfmt <file>` rewrites it; then `compose-check` below.
[group('gate')]
images:
    #!/usr/bin/env bash
    set -euo pipefail
    for t in hadolint dockerfmt dclint yamlfmt docker-compose jq; do
        command -v "$t" >/dev/null || { echo "images: $t is not installed -- run just tools" >&2; exit 2; }
    done
    python3 -I tools/check_dockerfile_pins.py
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | grep -zv '\.dockerignore$' | xargs -0 -r hadolint
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | grep -zv '\.dockerignore$' | xargs -0 -r -n1 dockerfmt --check -n
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r dclint --max-warnings 0
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r yamlfmt -lint
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r {{ just_executable() }} compose-check

# Each compose file given: Compose's own schema check (`config --no-interpolate -q`: unknown keys, wrong types; the
# standalone docker-compose binary, pinned in mise.toml, needs no daemon), then every `image:` pinned as
# `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine). The one exception is a2kay's own image,
# `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?...}`: it is built from the same commit, so there is no digest to write; the
# deploy names the tag CI built and smoked (docs/agents/compose.md). The prek hook runs this on staged compose files.
[private]
compose-check +files:
    #!/usr/bin/env bash
    set -euo pipefail
    rc=0
    for f in {{ files }}; do
        docker-compose -f "$f" config --no-interpolate -q || { rc=1; continue; }
        unpinned=$(docker-compose -f "$f" config --no-interpolate --format json | jq -r '.services[].image // empty
            | select(test("@sha256:[0-9a-f]{64}$") | not)
            | select(startswith("ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?") | not)')
        if [ -n "$unpinned" ]; then
            echo "$f: an image not pinned by digest (name:tag@sha256:<64 hex>):" >&2
            printf '%s\n' "$unpinned" | sed 's/^/  /' >&2
            rc=1
        fi
    done
    exit "$rc"

bootstrap:
    uv sync

dev: bootstrap

# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
# `a2kay status` and the server's /healthz report when the environment differs from the lock.
install-owner:
    python3 scripts/install_owner.py

# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
archive-verify:
    #!/usr/bin/env bash
    set -euo pipefail
    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
    git archive HEAD | tar -x -C "$dir"
    python3 -I "$dir/scripts/frozen_reinstall.py" --root "$dir"

# The pinned tools (mise.toml, locked by mise.lock; the shelf's ADR 0024). The user's own config is
# left out: its unlocked tools (`latest`) would make `--locked` refuse the whole install.
tools:
    mise trust --yes .
    MISE_IGNORED_CONFIG_PATHS="$HOME/.config/mise" mise install --locked
    npm ci --prefix ui --no-audit --no-fund

# The UI project's own tests (ui/tests, vitest, headless): `vitest run --coverage`, thresholds in ui/vitest.config.js (the
# measured value minus two points; a floor only rises). No Python test drives node or reads ui/ (ADR 0093 item 4).
[group('gate')]
ui-test:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    cd ui && npx --no-install vitest run --coverage

# The UI's stylesheet: Tailwind (npm, pinned exactly in ui/package.json, node pinned in mise.toml) compiles ui/tailwind.css into
# ui/style.css, which is committed so the server serves plain files. `ui-css-check` fails when the committed file is stale.
ui-css:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    npm run --prefix ui --silent ui-css

# The UI's types (a2kay-bde0.5): `tsc --noEmit` over ui/ with checkJs, strict and noUncheckedIndexedAccess, the types written as
# JSDoc in the modules and in ui/types.d.ts. The two vendored bundles are excluded and typed by small stubs
# (ui/markdown-it.d.ts, ui/d3-force.d.ts). app.js and livegraph.js carry a temporary `@ts-nocheck` (a2kay-bde0.7, a2kay-bde0.6).
[group('gate')]
ui-types:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    cd ui && npx --no-install tsc --noEmit

# The UI's lint (Biome, ui/biome.json): the recommended rules over the UI's own scripts, warnings failing too. The same tool runs on
# the staged files in the pre-commit hook.
[group('gate')]
ui-lint:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    cd ui && npx --no-install biome ci --error-on-warnings .

# The UI's layering (dependency-cruiser, ui/.dependency-cruiser.cjs): no cycles, no dead modules, and the pure modules never import
# the DOM modules (app, interact, livegraph, markdown).
[group('gate')]
ui-arch:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    cd ui && npx --no-install depcruise *.js --config .dependency-cruiser.cjs

# The gate's drift check for the stylesheet: builds to a temp file, compares, exit 1 on a difference (`npm run check-css`).
[group('gate')]
ui-css-check:
    [ -d ui/node_modules ] || npm ci --prefix ui --no-audit --no-fund
    npm run --prefix ui --silent check-css

# The suite plus the coverage floor, which guards against REGRESSION -- set below the
# current 94%, not at it, so a legitimate refactor is not blocked by a percentage point.
# Runs across every core (pytest-xdist); coverage measures each worker through its own
# subprocess patch (`[tool.coverage.run]`) and `combine` merges them. `--dist loadgroup` keeps
# each `xdist_group` on one worker: the cold-vault contracts (`tests/contracts/`) then build one
# vault and load the embedding model once, not once per worker. Coverage via
# `coverage run -m pytest` (NOT the pytest-cov plugin: it breaks duckdb's lazy C-extension import).
#
# CI splits this step across runners (`A2KAY_TEST_SHARD=i/n`, `tests/_shard.py`, a2kay-clhm): a shard's
# coverage is a slice of the whole, so a shard keeps its combined `.coverage` and leaves the floor to
# `coverage-floor`, which CI runs once over every shard's data.
[group('gate')]
test:
    rm -f .coverage .coverage.*
    printf 'tests\t\n' | uv run python -m any_gate test -- env COVERAGE_CORE=sysmon uv run coverage run -m pytest -n auto --dist loadgroup -q -p no:cov {{ gate_marks }}
    uv run coverage combine -q
    [ -n "${A2KAY_TEST_SHARD:-}" ] || {{ just_executable() }} coverage-floor

# The coverage floor over the combined `.coverage` (one run's, or every CI shard's after `coverage combine`).
coverage-floor:
    uv run coverage report --fail-under=90

# The inner loop: the gate's run without coverage (~13% faster), and any pytest arguments after it:
# `just test-fast tests/usecases`, `just test-fast --ignore=tests/usecases`, `just test-fast -n0 <file>`.
# Iterate here; finish on `just check`.
test-fast *args:
    printf 'tests\t\n' | uv run python -m any_gate test -- bash -c 'set -- "${@:1:$#-1}"; exec uv run pytest -n auto --dist loadgroup -q -p no:cov {{ gate_marks }} "$@"' _ {{ args }}

# The long-running tests (`slow`): each says why it takes over 3.5 s. Outside the gate; run it
# when you touch what they cover. An empty layer (pytest exit 5) is not a failure.
test-slow:
    #!/usr/bin/env bash
    set -uo pipefail
    printf 'tests\t\n' | uv run python -m any_gate test -- bash -c 'set -- "${@:1:$#-1}"; exec uv run pytest -n auto --dist loadgroup -q -p no:cov -m slow "$@"' _
    rc=$?
    if [ $rc -eq 5 ]; then echo "test-slow: no test is marked slow"; rc=0; fi
    exit $rc

# Which unit tests of one domain mutation proves redundant (research `test-pruning-method.md` §3.3):
# `just prune jobs`. It runs on a copy of the checkout, never in it: mutmut's trees and the per-mutant
# results stay under ~/.cache/a2kay/prune/, one folder per checkout, so a repeat re-runs only what
# changed; the report lands in `.prune/<domain>/`. It edits no test. `just prune jobs full` mutates
# every line any test covers in the domain, not only the candidates' lines, and lists the surviving
# mutants by function and the owned tests that catch nothing (`.prune/<domain>-full/`).
# mutmut and its generator's libraries are not project dependencies: uv adds them for this run only.
prune domain full="":
    uv run {{ prune_with }} python scripts/prune/run.py --domain {{ quote(domain) }} {{ if full != "" { "--full" } else { "" } }}

# Which function each unit test aims at (its act target: the last src call in its body), ranked by
# tests per function, with fan-out and complexity (research `test-merge-and-complexity.md` §2). The
# coverage contexts are `just prune`'s, in the same cache, so a run after either one is cached.
# Output: `.lineage/index.json` and `.lineage/ranking.md`, generated and never committed.
lineage:
    LINEAGE_REV=$(git rev-parse HEAD) LINEAGE_DIRTY=$(git status --porcelain -- src tests | wc -l | tr -d ' ') \
        uv run python scripts/lineage/build.py

# Every function changed against `git merge-base main HEAD` (the working tree included): complexity,
# branches, statements, fan-out and IO kinds before and after, and its tests from the last
# `just lineage`. Host, ~2 s. It reports and never fails: as a gate it would have stopped 7 of
# the 16 src commits among the last 30 (research §4 addendum). `just change-report <ref>` compares
# to another ref.
change-report base="":
    uv run python scripts/lineage/check.py {{ if base != "" { "--base " + quote(base) } else { "" } }}

# evals/ is linted, formatted and typed like the code. scripts/ (prune, lineage, change-report) is
# linted and formatted with the code too, but not
# type-checked: the prune runner drives mutmut's untyped internals by design.
[group('gate')]
lint:
    uv run ruff check src tests evals scripts
    uv run ruff format --check src tests evals scripts

format:
    uv run ruff format src tests evals scripts
    uv run ruff check --fix src tests evals scripts

[group('gate')]
typecheck:
    uv run pyrefly check src tests evals

# Architectural layering lint (import-linter). Enforces a2kay's own import layering
# in `pyproject.toml` `[tool.importlinter]`: core & routers never import the
# composition root, and core stays below the verb surface. Config-driven, so no
# inline suppressions needed.
[group('gate')]
archlint:
    uv run lint-imports

# The evals (`evals/`, ADR 0067): every check that needs real model weights, each one folder with a
# `__main__`, run warm and compared with the baseline recorded beside it. `just eval` runs them all,
# `just eval retrieval` one. Never part of `check`: they load real models (minutes, gigabytes).
# Reports: `.eval/<name>/`. The retrieval eval loads the embedding model (~1 min); the models eval
# (`evals/models/`) pulls what the cache misses, then checks both models on their real weights.
eval *names:
    #!/usr/bin/env bash
    set -euo pipefail
    all=(); for d in evals/*/__main__.py; do d=${d%/__main__.py}; all+=("${d#evals/}"); done
    # Words starting with "-" are flags for each eval (`just eval retrieval --floor`); the rest are eval names.
    picked=(); flags=(); for w in {{ names }}; do case "$w" in -*) flags+=("$w");; *) picked+=("$w");; esac; done
    [ "${#picked[@]}" -gt 0 ] || picked=("${all[@]}")
    for n in "${picked[@]}"; do
        [ -f "evals/$n/__main__.py" ] || { echo "eval: no eval named $n (evals: ${all[*]})" >&2; exit 2; }
    done
    for n in "${picked[@]}"; do
        echo "--- eval $n" >&2
        uv run python -m "evals.$n" --out-dir ".eval/$n" ${flags[@]+"${flags[@]}"}
    done

# Filing eval (a2kay-wl94.20): cold agents file fictional call, 1:1 and dictation material into a
# generated vault, one isolated folder per run. Subcommands: `vault` (template), `prepare` / `batch`
# (run folders and the prompts), `measure` (the numbers table). A person or an orchestrating agent runs
# the prompts; no model is called here and none of it is in `check`. See evals/filing/README.md.
eval-filing *args:
    uv run python -m evals.filing {{ args }}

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

# Typos across code, docstrings, specs and docs. Config (skips + the words we mean on
# purpose) is `[tool.codespell]`. The compose files go to typos (pinned in mise.toml; config typos.toml), which also
# reads service, volume and image names.
[group('gate')]
spell:
    uv run codespell src tests evals docs README.md AGENTS.md CLAUDE.md CONTEXT.md justfile
    @command -v typos >/dev/null || { echo "spell: typos is not installed -- run just tools" >&2; exit 2; }
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r typos

# Dependency hygiene. First, uv.lock must match pyproject.toml: `uv run` and `uv sync --frozen`
# never notice a stale lock. Then deptry: declared-but-unused, used-but-undeclared, and used-via-transitive. The shelf runs it
# per package; a2kay is one package, so it runs once over `src`. --known-first-party silences the
# src-layout self-import DEP003 noise.
[group('gate')]
deps:
    uv lock --check
    uv run deptry src --known-first-party a2kay
