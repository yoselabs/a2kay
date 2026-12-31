# rendered by `blueprint gate render` sha256=e107363fb0fa22bc: never edit
# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Image files: Dockerfiles (hadolint, dockerfmt, BuildKit's `docker build --check`) and compose files (safety policy, yamlfmt, Compose's schema check).
# `docker build --check` parses and lints the Dockerfile with BuildKit and runs no layer; a failing RUN is the image build's.
[group('gate')]
[script]
images:
    for t in hadolint dockerfmt docker yamlfmt conftest; do
        command -v "$t" >/dev/null || { echo "images: $t is not installed -- run just tools" >&2; exit 2; }
    done
    rc=0
    uv run --project backend python -I -m blueprint.dockerfile_safety || rc=1
    uv run --project backend python -I -m blueprint.recipes.check_dockerfile_pins || rc=1
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; } | xargs -0 -r hadolint -c .config/hadolint.yaml || rc=1
    git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; } | xargs -0 -r -n1 dockerfmt --check -n || rc=1
    while IFS= read -r -d "" f; do ctx=$(uv run --project backend python -I -m blueprint.image_placement "$f") || { rc=1; continue; }; docker build --check -f "$f" "$ctx" || rc=1; done < <(git ls-files -z '*Dockerfile' '*Dockerfile.*' '*Containerfile' | { grep -zv '\.dockerignore$' || true; })
    uv run --project backend python -I -m blueprint.compose_pins --exempt "ghcr.io/yoselabs/a2kay:\${IMAGE_TAG:?" || rc=1
    uv run --project backend python -I -m blueprint.compose_safety || rc=1
    git ls-files -z '*compose*.yml' '*compose*.yaml' | xargs -0 -r yamlfmt -conf .config/yamlfmt.yaml -lint || rc=1
    uv run --project backend python -I -m blueprint.compose_schema || rc=1
    exit "$rc"
