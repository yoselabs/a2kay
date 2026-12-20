# rendered by `blueprint gate render` sha256=ea5a0e7f76b8baf5: never edit
# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Image files: Dockerfiles (hadolint, dockerfmt, BuildKit's `docker build --check`) and compose files (dclint, yamlfmt, Compose's schema check).
# `docker build --check` parses and lints the Dockerfile with BuildKit and runs no layer; a failing RUN is the image build's.
[group('gate')]
[script]
images:
    for t in hadolint dockerfmt docker dclint yamlfmt; do
        command -v "$t" >/dev/null || { echo "images: $t is not installed -- run just tools" >&2; exit 2; }
    done
    rc=0
    uv run --project backend python -I -m blueprint.recipes.check_dockerfile_pins || rc=1
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; } | xargs -0 -r hadolint -c .config/hadolint.yaml || rc=1
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; } | xargs -0 -r -n1 dockerfmt --check -n || rc=1
    while IFS= read -r -d "" f; do case "$f" in deploy/*) ctx=. ;; *) ctx=$(dirname "$f") ;; esac; docker build --check -f "$f" "$ctx" || rc=1; done < <(git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; })
    # shellcheck disable=SC2016
    uv run --project backend python -I -m blueprint.compose_pins --exempt 'ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?' || rc=1
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r dclint -c .config/dclintrc.json --max-warnings 0 || rc=1
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r yamlfmt -conf .config/yamlfmt.yaml -lint || rc=1
    compose() { if command -v docker-compose >/dev/null; then docker-compose "$@"; else docker compose "$@"; fi; }
    while IFS= read -r -d "" f; do compose -f "$f" config --no-interpolate -q || rc=1; done < <(git ls-files -z '*compose*.yml' '*compose*.yaml')
    exit "$rc"
