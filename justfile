import '.blueprint/node.just'
import '.blueprint/images.just'
import '.blueprint/generated.just'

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

# The gate leaves one layer out: `slow` (over 3.5 s for a stated reason, `uv run pytest -n auto -m slow`). The
# models are fake in every test, a2kay children included (`A2KAY_FAKE_MODELS`, `tests/conftest.py`),
# so the gate needs no download; what a real model embeds is an eval (`just eval models`, ADR 0067).

# The contract the web UI and the backend meet at (epic a2kay-bde0): `contract/schema.json` from the wire models, one
# real reply per call the UI makes in `contract/samples/`, and the shipped kind names in `contract/kinds.json`. This
# rewrites them; run it after a wire model, a shipped kind or a verb's reply changes. Running it twice changes nothing.
[group('gate')]
contract:
    uv run python tools/contract/contract.py

# Each compose file given: Compose's own schema check (`config --no-interpolate -q`: unknown keys, wrong types; the
# standalone docker-compose binary, pinned in mise.toml, needs no daemon), then every `image:` pinned as
# `name:tag@sha256:<64 hex>` (tag for the human, digest for the machine). The one exception is a2kay's own image,
# `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?...}`: it is built from the same commit, so there is no digest to write; the
# deploy names the tag CI built and smoked (docs/agents/compose.md). The prek hook runs this on staged compose files; the gate runs it
# over every compose file as `compose-pins` (the rendered `images` step has Compose's schema check, not the digest rule).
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

# The gate's digest-pin rule for compose files: `compose-check` over every tracked one.
[group('gate')]
compose-pins:
    #!/usr/bin/env bash
    set -euo pipefail
    for t in docker-compose jq; do
        command -v "$t" >/dev/null || { echo "compose-pins: $t is not installed -- run just tools" >&2; exit 2; }
    done
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r {{ just_executable() }} compose-check

# The owner's install (the Mac): a2kay as a uv tool holding exactly the versions uv.lock pins. A bare
# `uv tool install` resolves afresh and ignores the lock (a2kay-spf5). Run it again after each git pull;
# `a2kay status` and the server's /healthz report when the environment differs from the lock.
install-owner:
    python3 tools/owner_install/owner_install.py install

# The archive gate's frozen reinstall (a2kay-p0h0.100): `git archive` HEAD into a temp dir (so no .git, and
# only committed files), reinstall it from uv.lock into a disposable venv and compare the installed
# distributions with the lock (core/lock_drift). Never touches the owner's uv tool, vault or config.
# Needs a uv cache or network for the locked wheels, so it is a release lane, not a `check` step.
archive-verify:
    #!/usr/bin/env bash
    set -euo pipefail
    dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
    git archive HEAD | tar -x -C "$dir"
    python3 "$dir/tools/owner_install/owner_install.py" verify --root "$dir"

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
