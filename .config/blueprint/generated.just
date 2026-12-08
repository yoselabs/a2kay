# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.

# contract: what `uv run --project backend python backend/tools/contract/contract.py --out {out}` writes into a temp folder equals the committed contract.
[group('gate')]
generated-contract:
    uv run --project backend python -I -m blueprint.generated contract

# ui-css: what `just frontend::install && frontend/node_modules/.bin/tailwindcss -i frontend/tailwind.css -o {out}/frontend/style.css --minify` writes into a temp folder equals the committed frontend/style.css.
[group('gate')]
generated-ui-css:
    uv run --project backend python -I -m blueprint.generated ui-css

# ui-api-types: what `pnpm --dir frontend/gen install --frozen-lockfile --silent && frontend/gen/node_modules/.bin/openapi-typescript contract/openapi.json -o {out}/frontend/api.d.ts --default-non-nullable false` writes into a temp folder equals the committed frontend/api.d.ts.
[group('gate')]
generated-ui-api-types:
    uv run --project backend python -I -m blueprint.generated ui-api-types
