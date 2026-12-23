import '.config/blueprint/dev.just'

import '.config/blueprint/guards.just'

import '.config/blueprint/workflows.just'

import '.config/blueprint/node.just'
import '.config/blueprint/images.just'
import '.config/blueprint/generated.just'

set allow-duplicate-recipes

# The gate's common recipes (check, steps, guard, preset, blueprint, secrets, beads-lint, ...) are rendered into .blueprint/ by `uv run --project backend blueprint gate render`;
# a recipe defined below replaces the rendered one of the same name.
import '.config/blueprint/base.just'
import '.config/blueprint/python.just'

# Definition of Done: `just check` green over the WHOLE repo -- no carve-outs (AGENTS.md §1).
#
# The runner is just (the shelf's ADR 0023): pinned in mise.toml (the Python stack lives in
# backend/, so there is no root pyproject to carry it), run as `just <recipe>`. Each recipe is one tool doing one job; `check` is the gate.
#
# No backticks anywhere in this file: `just --dry-run` evaluates them, and blueprint's
# gate.one-command dry-runs `check` and reads this graph from `just --dump --dump-format json`.
# Anything that needs a command's output lives inside a recipe line or a `[script]` recipe.

set shell := ["bash", "-euo", "pipefail", "-c"]

# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `uv run pytest -n auto -m slow`). The
# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `backend/tests/conftest.py`),
# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).

# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
[group('gate')]
contract:
    uv run --project backend python backend/tools/contract/contract.py

# A fresh clone, ready to work: the backend's locked environment, the frontend's locked packages and the commit hooks. The tools
# themselves (uv, just, node, prek, ...) come from `mise install` first (mise.toml pins them).
[group('setup')]
install:
    uv sync --project backend --locked
    pnpm install --frozen-lockfile --dir frontend
    pnpm --dir frontend exec playwright install chromium
    prek install -c .config/pre-commit-config.yaml

# Replaces the rendered `gate-start`: the node packages are installed once, before the steps start. Left to the steps,
# `frontend::install` returns as soon as node_modules/ exists, so a step starting mid-install runs on half the packages.
[private]
gate-start:
    pnpm install --frozen-lockfile --dir frontend
    uv run --project backend python -m gate_runner start

# The accessibility checkup (on demand, never in `check` or `check-all`, strategy 2026-12-11 section 4): axe-core in Chromium over the
# UI vault (backend/tools/contract/ui_vault.py, a real a2kay on a seeded throwaway vault, fake models) and the committed frontend/dist,
# four routes in light and dark. Writes frontend/test-results/a11y/report.md (P1 critical, P2 serious, P3 the rest, check = axe cannot
# decide), report.json and a PNG per violating node; exits 1 on a P1 or P2. `just a11y entity` runs the states whose name contains it.
[group('test')]
[script]
[working-directory('frontend')]
a11y route='.':
    exec pnpm exec playwright test --project=a11y --grep "{{ route }}"

# The layout probes (T2 of the UI testing strategy): computed style and geometry in Chromium over the same UI vault, one test per
# browser-pass defect (frontend/tests/browser/layout/). Both `check` and `check-all` list it as the step of the same name. Its inputs match no
# file, so `check` skips it only where a gate receipt exists; a fresh clone has none and runs it. `just ui-browser entity` runs the tests whose title or file contains it.
[group('test')]
[script]
[working-directory('frontend')]
ui-browser filter='.': frontend::install
    pnpm exec playwright install chromium
    exec pnpm exec playwright test --project=browser --grep "{{ filter }}"

# The one app: frontend/dist (the committed Vite build; `just frontend::build` makes it) into the backend package (tools/build_static.py;
# no node needed), then the wheel (backend/dist/). The installed wheel serves the UI from `a2kay/ui`.
[group('setup')]
build:
    python3 tools/build_static.py
    uv build --project backend --wheel

# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
# `a2kay status` and the server's /healthz report when the environment differs from the lock.
install-owner:
    python3 tools/owner_install/owner_install.py install

# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
[script]
archive-verify:
    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
    git archive HEAD | tar -x -C "$dir"
    python3 "$dir/tools/owner_install/owner_install.py" verify --root "$dir"

# The evals (`evals/`, ADR 0067): every check that needs real model weights, each one folder with a
# `__main__`, run warm and compared with the baseline recorded beside it. `just eval` runs them all,
# `just eval retrieval` one. Never part of `check`: they load real models (minutes, gigabytes).
# Reports: `backend/.eval/<name>/`. The retrieval eval loads the embedding model (~1 min); the models eval
# (`evals/models/`) pulls what the cache misses, then checks both models on their real weights.
[script]
[working-directory('backend')]
eval *names:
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
[working-directory('backend')]
eval-filing *args:
    uv run python -m evals.filing {{ args }}
