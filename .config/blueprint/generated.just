# rendered by `blueprint gate render` sha256=3abf262152789b58: never edit
# A recipe of the same name in the repo's justfile replaces these only through a declared override (gate.recipe-shadowing).
# Generated files are current: each `[[tool.blueprint.gate.generated]]` entry is one step.

# contract: what `uv run --project backend python backend/tools/contract/contract.py --out {out}` writes into a temp folder equals the committed contract.
[group('gate')]
generated-contract:
    uv run --project backend python -I -m blueprint.generated contract

# ui-api-types: what `pnpm --dir frontend install --frozen-lockfile --silent && mkdir -p {out}/frontend/src/shared/api && cp frontend/src/shared/api/mutator.ts {out}/frontend/src/shared/api/ && GEN_OUT={out}/frontend/src/gen pnpm --dir frontend exec orval --config orval.config.ts` writes into a temp folder equals the committed frontend/src/gen.
[group('gate')]
generated-ui-api-types:
    uv run --project backend python -I -m blueprint.generated ui-api-types
