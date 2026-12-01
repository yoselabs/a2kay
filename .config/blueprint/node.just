# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# The node stack: each step runs the tool whose config the folder commits (Biome, tsc, knip, dependency-cruiser,
# vitest), after one locked install.

# The node packages, installed once from the frozen lockfile. The gate starts every step at once and each needs them, so a
# fresh clone would run several installs into one folder: the first takes a lock (mkdir is atomic; macOS has no flock) holding its
# pid, the rest wait for it, then find the packages there. The lock is an absolute path, released on any exit; one whose owner is dead
# is reclaimed; a wait longer than BLUEPRINT_INSTALL_WAIT seconds (default 600) fails naming the lock and its holder;
# after BLUEPRINT_INSTALL_NOTICE seconds (default 10) it says it waits.
[private]
ui-install:
    #!/usr/bin/env bash
    set -euo pipefail
    root="$PWD"
    lock="$root/frontend/.node-install.lock"
    [ -d "$root/frontend/node_modules" ] && exit 0
    limit="${BLUEPRINT_INSTALL_WAIT:-600}"
    waited=0
    until mkdir "$lock" 2>/dev/null; do
        holder="$(cat "$lock/pid" 2>/dev/null || true)"
        if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then
            echo "ui-install: reclaiming $lock, its holder pid $holder is dead" >&2
            rm -rf "$lock"
            continue
        fi
        if [ "$waited" -ge "$limit" ]; then
            echo "ui-install: waited ${limit}s for $lock, held by pid ${holder:-unknown}; delete it if no install runs" >&2
            exit 1
        fi
        if [ "$waited" -eq "${BLUEPRINT_INSTALL_NOTICE:-10}" ]; then
            echo "ui-install: waiting for $lock, held by pid ${holder:-unknown}; fails after ${limit}s" >&2
        fi
        waited=$((waited + 1))
        sleep 1
    done
    trap 'rm -rf "$lock"' EXIT
    echo "$$" > "$lock/pid"
    [ -d "$root/frontend/node_modules" ] || ( cd frontend && pnpm install --frozen-lockfile )

# Biome over the folder (format and lint), warnings failing too.
[group('gate')]
ui-lint: ui-install
    cd frontend && pnpm exec biome ci --error-on-warnings .

# tsc over the folder, nothing emitted.
[group('gate')]
ui-types: ui-install
    cd frontend && pnpm exec tsc --noEmit

# knip: no unused or unlisted dependency, no unused export.
[group('gate')]
ui-deps: ui-install
    cd frontend && pnpm exec knip

# dependency-cruiser: the layering rules of the folder's config.
[group('gate')]
ui-arch: ui-install
    cd frontend && pnpm exec depcruise *.js --config .dependency-cruiser.cjs

# vitest, headless, run once.
[group('gate')]
ui-test: ui-install
    cd frontend && pnpm exec vitest run --coverage
