# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.

# contract: what `uv run python tools/contract/contract.py --out {out}` writes into a temp folder equals the committed contract.
[group('gate')]
generated-contract:
    uv run python -I -m blueprint.generated contract

# ui-css: what `just ui-install && ui/node_modules/.bin/tailwindcss -i ui/tailwind.css -o {out}/ui/style.css --minify` writes into a temp folder equals the committed ui/style.css.
[group('gate')]
generated-ui-css:
    uv run python -I -m blueprint.generated ui-css
