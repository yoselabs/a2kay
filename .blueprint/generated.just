# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.

# contract: what `uv run --project backend python backend/tools/contract/contract.py --out {out}` writes into a temp folder equals the committed contract.
[group('gate')]
generated-contract:
    uv run --project backend python -I -m blueprint.generated contract

# ui-css: what `just ui-install && frontend/node_modules/.bin/tailwindcss -i frontend/tailwind.css -o {out}/frontend/style.css --minify` writes into a temp folder equals the committed frontend/style.css.
[group('gate')]
generated-ui-css:
    uv run --project backend python -I -m blueprint.generated ui-css
