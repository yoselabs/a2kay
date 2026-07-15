.PHONY: bootstrap test cov lint format typecheck archlint check clean dev

bootstrap:
	uv sync

dev: bootstrap

test:
	uv run pytest

# Coverage via `coverage run -m pytest` (NOT the pytest-cov plugin): pytest-cov's
# early instrumentation breaks duckdb's lazy C-extension import; this path does not.
cov:
	uv run coverage run --source=src/a2kay/routers,src/a2kay/services -m pytest -q -p no:cov
	uv run coverage report

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

typecheck:
	uv run ty check src

# Architectural layering lint (import-linter). Replaces a2kit's structural lint in
# the DoD (sunset-a2kit-dependency Phase 1). a2kit's AK### rules on a2kay were
# a2kit-DSL-structural (surface manifests, typed-extras namespace, a2kit's own
# package layer DAG) — they die with the App and had no a2kay-specific intent to
# port. What survives is a2kay's own import layering, enforced in `pyproject.toml`
# `[tool.importlinter]`: core & routers never import the composition root, and core
# stays below the verb surface. Config-driven, so no inline suppressions needed.
archlint:
	uv run lint-imports

# Definition of Done — the full gate across the whole codebase, no carve-outs.
# ruff (lint + format) + ty + the architectural import lint + the test suite must
# all pass. See AGENTS.md.
check: lint typecheck archlint test

clean:
	rm -rf .pytest_cache .ruff_cache .ty_cache .coverage htmlcov dist build
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
