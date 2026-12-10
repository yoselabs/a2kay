# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it
# only through a declared override (gate.recipe-shadowing).
# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.

# contract: what `uv run --project backend python backend/tools/contract/contract.py --out {out}` writes into a temp folder equals the committed contract.
[group('gate')]
generated-contract:
    uv run --project backend python -I -m blueprint.generated contract

# ui-api-types: what `pnpm --dir frontend/gen install --frozen-lockfile --silent && GEN_OUT={out}/frontend/src/gen frontend/gen/node_modules/.bin/openapi-ts -f frontend/gen/openapi-ts.config.ts` writes into a temp folder equals the committed frontend/src/gen.
[group('gate')]
generated-ui-api-types:
    uv run --project backend python -I -m blueprint.generated ui-api-types
