# rendered by `blueprint gate render` sha256=f7be82d70e5d03ea: never edit
# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# GitHub workflows: actionlint (pinned in .config/mise.toml), and every `uses:` pinned to a SHA or a digest.
[group('gate')]
[script]
workflows:
    command -v actionlint >/dev/null || { echo "workflows: actionlint is not installed -- run just tools" >&2; exit 2; }
    rc=0
    git ls-files -z '.github/workflows/*.yml' '.github/workflows/*.yaml' | xargs -0 -r actionlint || rc=1
    uv run --project backend python -I -m blueprint.workflow_pins || rc=1
    exit "$rc"
