.PHONY: bootstrap test cov lint typecheck a2lint check clean dev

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
	uv run ruff check src tests packages
	uv run ruff format --check src tests packages

format:
	uv run ruff format src tests packages
	uv run ruff check --fix src tests packages

typecheck:
	uv run ty check src packages/convert-md/src packages/anyllm/src packages/anyembed/src packages/git-porcelain/src

# a2kit's own architectural lint. Three static codes are disabled with reasons
# (a2kit's AK### codes can't be inline-`# noqa`'d — ruff's parser rejects them).
# NOTE: a2kit 0.43 removed the legacy A2K### code aliases — these are the new
# spellings (A2K008→AK008, A2K017→AK017, A2K-NO-DICT-STR-ANY→AK214):
#   AK008  — `read` is our spec-mandated entity verb; it collides only
#            with a2kit's built-in capability NAME, not behavior.
#   AK017  — `edge_filter` is a plain list, not a Lazy resource.
#   AK214  — frontmatter / audit-args dicts are arbitrary by contract.
# Rego allowlists (upper-bound, body-dup, name-collision, GHA vendors) live in
# policies/data.json with per-entry reasons.
a2lint:
	uv run a2kit lint static src/a2kay --disabled AK008 --disabled AK017 --disabled AK214
	uv run a2kit lint rego src/a2kay
	uv run a2kit lint runtime --import "a2kay.app:build_app"

# Definition of Done — the full gate across the whole codebase, no carve-outs.
# ruff (lint + format) + ty + a2kit's architectural lint + the test suite must
# all pass. See AGENTS.md.
check: lint typecheck a2lint test

clean:
	rm -rf .pytest_cache .ruff_cache .ty_cache .coverage htmlcov dist build
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
