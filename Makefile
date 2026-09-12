.PHONY: bootstrap test cov lint format typecheck archlint check clean dev fixture-vault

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
	uv run pyrefly check

# Architectural layering lint (import-linter). Enforces a2kay's own import layering
# in `pyproject.toml` `[tool.importlinter]`: core & routers never import the
# composition root, and core stays below the verb surface. Config-driven, so no
# inline suppressions needed.
archlint:
	uv run lint-imports

# Definition of Done — the full gate across the whole codebase, no carve-outs.
# ruff (lint + format) + pyrefly + the architectural import lint + the test suite must
# all pass. See AGENTS.md.
check: lint typecheck archlint test

clean:
	rm -rf .pytest_cache .ruff_cache .pyrefly_cache .coverage htmlcov dist build
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

# app — build the dev macOS menu-bar bundle (dist/a2kay.app + .dmg).
#
# A thin-launcher .app that shells out to THIS uv-managed checkout (rumps via the
# `desktop` extra). Ad-hoc signed, NOT notarized — a dev artifact, not a store build.
# Recipients need the checkout + uv, and right-click → Open once (Gatekeeper).
#
# A .app launches with cwd=/, so the vault to serve is baked in. Defaults to this
# checkout; point it at a real vault with:  make app VAULT=/path/to/a2kay-vault
VAULT ?=
app:
	packaging/macos/build_app.sh --dmg $(if $(VAULT),--vault "$(VAULT)")

# fixture-vault — an isolated, WRITABLE copy of a real vault for safe testing.
#
# The sunset/owner-bridge work must be exercised against realistically-shaped data,
# but the real vault is single-owner (DuckDB lock) and read-only per AGENTS.md §2.
# This makes a throwaway copy of the vault markdown + `.a2kay/` portable config. The
# `.duckdb` sidecars are NOT copied — they live under config_root, not the vault, and
# rebuild cold on first serve (build_components runs index_vault on boot). Combined
# with a fresh CFG (config home) the fixture is doubly isolated: its own sidecars,
# its own lock, its own git history — the real vault is never touched or contended.
#
#   make fixture-vault SRC=/path/to/real/vault [DEST=.fixtures/vault] [CFG=.fixtures/config]
#   cd .fixtures/vault && A2KAY_CONFIG_HOME=$(abspath $(CFG)) uv run python -m a2kay serve
SRC ?=
DEST ?= .fixtures/vault
CFG ?= .fixtures/config
fixture-vault:
	@test -n "$(SRC)" || { echo "SRC is required:  make fixture-vault SRC=/path/to/real/vault"; exit 2; }
	@test -d "$(SRC)/.a2kay" || { echo "SRC '$(SRC)' has no .a2kay/ — not an a2kay vault"; exit 2; }
	@mkdir -p "$(DEST)" "$(CFG)"
	rsync -a --delete --exclude '*.duckdb' --exclude '*.duckdb.wal' "$(SRC)/" "$(DEST)/"
	@echo
	@echo "Fixture vault ready: $(DEST)  (writable copy — real vault untouched, sidecars excluded)"
	@echo "Serve it fully isolated (own sidecars + lock under $(CFG)):"
	@echo "  cd $(DEST) && A2KAY_CONFIG_HOME=$(abspath $(CFG)) uv run python -m a2kay serve"
	@echo "Sidecars build cold from the copied markdown on first serve."

guard:
	@g=tools/hooks/forbid-local-shelf-source.py; \
	 [ -f "$$g" ] || g="$${SHELF_HOME:-../shelf}/tools/hooks/forbid-local-shelf-source.py"; \
	 [ -f "$$g" ] || g="$$HOME/Workspaces/shelf/tools/hooks/forbid-local-shelf-source.py"; \
	 if [ -f "$$g" ]; then python3 "$$g" --committed; \
	 else echo "guard: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi

spell:
	uv run codespell packages tests tools docs catalog use-cases ledger README.md AGENTS.md CLAUDE.md

# dependency hygiene per package (unused / missing / transitive). deptry reads each
# package's own pyproject from its dir; --known-first-party (the src import name)
# silences the src-layout self-import DEP003 noise.
deps:
	@for p in packages/*/; do \
	  imp=$$(ls "$$p/src"); \
	  echo "-- deptry $$p (first-party: $$imp)"; \
	  ( cd "$$p" && uv run deptry . --known-first-party "$$imp" ) || exit 1; \
	done

# tests with coverage; the floor guards against REGRESSION (set just below current).
# Substrate adapters (docling/torch/subprocess) are legitimately hard to unit-test,
# so the floor is a rot-guard, not a vanity number. Raise it as coverage climbs.
