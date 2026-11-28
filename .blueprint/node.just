# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# The node stack: each step runs the tool whose config the folder commits (Biome, tsc, knip, dependency-cruiser,
# vitest), after one locked install.

# The node packages, installed once from the frozen lockfile. The gate starts every step at once and each needs them, so a
# fresh clone would run several installs into one folder: the first takes a lock (mkdir is atomic; macOS has no flock) and the rest
# wait for it, then find the packages there. A killed run leaves the lock folder behind: delete frontend/.node-install.lock.
[private]
ui-install:
    #!/usr/bin/env bash
    set -euo pipefail
    [ -d frontend/node_modules ] && exit 0
    until mkdir frontend/.node-install.lock 2>/dev/null; do sleep 1; done
    trap 'rmdir frontend/.node-install.lock' EXIT
    [ -d frontend/node_modules ] || cd frontend && npm ci --no-audit --no-fund

# Biome over the folder (format and lint), warnings failing too.
[group('gate')]
ui-lint: ui-install
    cd frontend && npx --no-install biome ci --error-on-warnings .

# tsc over the folder, nothing emitted.
[group('gate')]
ui-types: ui-install
    cd frontend && npx --no-install tsc --noEmit

# knip: no unused or unlisted dependency, no unused export.
[group('gate')]
ui-deps: ui-install
    cd frontend && npx --no-install knip

# dependency-cruiser: the layering rules of the folder's config.
[group('gate')]
ui-arch: ui-install
    cd frontend && npx --no-install depcruise *.js --config .dependency-cruiser.cjs

# vitest, headless, run once.
[group('gate')]
ui-test: ui-install
    cd frontend && npx --no-install vitest run --coverage
