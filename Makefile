.PHONY: bootstrap check-host test-model test-slow test-image check-container _check-container test-container _test-container prune _prune lineage change-report test test-fast test-usecases test-usecases-git test-unit check-fast cov lint format typecheck archlint guard preset blueprint spell deps check clean dev fixture-vault eval-retrieval

bootstrap:
	uv sync

dev: bootstrap

# The suite plus the coverage floor, which guards against REGRESSION — set below the
# current 94%, not at it, so a legitimate refactor is not blocked by a percentage point.
# Runs across every core (pytest-xdist); coverage measures each worker through its own
# subprocess patch (`[tool.coverage.run]`) and `combine` merges them (~2.5 min, against
# ~10 single-process). `--dist loadgroup` keeps each `xdist_group` on one worker: the
# cold-vault contracts (`tests/contracts/`) then build one vault and load the embedding
# model once, not once per worker; ungrouped tests still spread by load. Coverage via `coverage run -m pytest` (NOT the pytest-cov plugin).
# The gate runs every scenario on real git (`A2KAY_USECASES_GIT=1`), as production does; it
# costs ~17 s over the plain run (measured 2026-10-09: 56 s against 39 s for 205 scenarios).
# Two layers stay out of it (`GATE_MARKS`): `model` (real weights, `make test-model`) and `slow`
# (over 3.5 s for a stated reason, `make test-slow`). The models are fake everywhere else, a2kay
# children included (`A2KAY_FAKE_MODELS`, `tests/conftest.py`), so the gate needs no download.
GATE_MARKS := -m "not model and not slow"
test:
	rm -f .coverage .coverage.*
	A2KAY_USECASES_GIT=1 COVERAGE_CORE=sysmon uv run coverage run -m pytest -n auto --dist loadgroup -q -p no:cov $(GATE_MARKS)
	uv run coverage combine -q
	uv run coverage report --fail-under=90

# The inner loop: the same run without coverage. Iterate here; finish on `make check`.
test-fast:
	A2KAY_USECASES_GIT=1 uv run pytest -n auto --dist loadgroup -q -p no:cov $(GATE_MARKS)

# The real-model layer: every `model` test, the cold-vault contracts' text questions
# (`tests/contracts/_cases.py`) among them, on the embedding model in the Hugging Face cache. Where that cache is missing (cloud, CI)
# it is skipped, and says so: a skip that prints nothing reads as a pass.
EMBED_MODEL_DIR := models--ggml-org--embeddinggemma-300M-GGUF
test-model:
	@if [ -n "$(HF_CACHE)" ] && [ -d "$(HF_CACHE)/hub/$(EMBED_MODEL_DIR)" ]; then \
	     uv run pytest -n auto --dist loadgroup -q -p no:cov -m model; \
	 else echo "test-model: SKIPPED -- $(EMBED_MODEL_DIR) is not in the Hugging Face cache; the real-model layer did not run"; fi

# The long-running tests (`slow`): each says why it takes over 3.5 s. Outside the gate; run it
# when you touch what they cover. An empty layer (pytest exit 5) is not a failure.
test-slow:
	A2KAY_USECASES_GIT=1 uv run pytest -n auto --dist loadgroup -q -p no:cov -m slow; rc=$$?; [ $$rc -ne 5 ] || { echo "test-slow: no test is marked slow"; rc=0; }; exit $$rc

# The use-case scenarios only (`tests/usecases/`, ADR 0047), for iterating: plain vaults whose history records each commit instead of running git, so every write still
# passes the refuse-list, and a check after each scenario that nothing was refused or lost; the
# `history` domain and `@git` scenarios on real git (use-case-layer design §3a-revised).
# `@pending` scenarios are collected and skipped; a single feature runs faster with `-n0`.
test-usecases:
	uv run pytest tests/usecases -q -p no:cov -n 8 --dist loadgroup $(GATE_MARKS)

# Every scenario on real git (`A2KAY_USECASES_GIT=1`), as `make check` runs them.
test-usecases-git:
	A2KAY_USECASES_GIT=1 uv run pytest tests/usecases -q -p no:cov -n 8 --dist loadgroup $(GATE_MARKS)

# Everything except the use-case scenarios.
test-unit:
	uv run pytest -n auto --dist loadgroup -q -p no:cov --ignore=tests/usecases $(GATE_MARKS)

# The same gates in a Linux container (OrbStack or any Docker). On the macOS host every process and
# file is scanned, which makes the suite and mutation runs 12-17x slower (research
# `test-pruning-method.md` §1). The code is copied into the image (`scripts/prune/test.Dockerfile`),
# never bind-mounted: a bind mount brings the slow path back. A code change rebuilds only the last
# layer. The shelf clone goes in as a second build context, for `guard` and `preset` (and any
# shelf package on a local path); the committed pyproject.toml as a third, for `guard`.
# One image per checkout, so parallel worktrees never run each other's code. Override the volume
# prefix to keep another worktree's mutmut trees apart: `make prune PRUNE_VOLUMES=a2kay-prune-x`.
TEST_IMAGE ?= a2kay-test-$(notdir $(CURDIR))
PRUNE_VOLUMES ?= a2kay-prune
# The `model` tests read the host's model cache, read-only (the image runs offline).
HF_CACHE ?= $(firstword $(wildcard $(HF_HOME) $(HOME)/.cache/huggingface))
TEST_RUN := docker run --rm $(if $(HF_CACHE),-v $(HF_CACHE):/root/.cache/huggingface:ro)
SHELF_CLONE ?= $(firstword $(wildcard $(SHELF_HOME) ../shelf $(HOME)/Workspaces/shelf))
test-image:
	@test -n "$(SHELF_CLONE)" || { echo "test-image: shelf clone not found (set SHELF_HOME)" >&2; exit 2; }
	@mkdir -p .prune/head && git show HEAD:pyproject.toml > .prune/head/pyproject.toml
	docker build -q -f scripts/prune/test.Dockerfile --build-context shelf=$(SHELF_CLONE) \
	    --build-context head=.prune/head -t $(TEST_IMAGE) .

# The queue: at most CONTAINER_SLOTS (default 2) of the heavy container jobs below run at once on
# this machine, image build included; the rest wait and say so. A slot is a kernel lock under
# ~/.cache/a2kay/, released when its holder dies (`scripts/container_slot.py`). In CI and inside a
# container there is no queue.
CONTAINER_SLOTS ?= 2
QUEUE := $(if $(or $(CI),$(wildcard /.dockerenv)),,python3 scripts/container_slot.py --slots $(CONTAINER_SLOTS) --)

# `make check`, whole, inside the container.
check-container:
	$(QUEUE) $(MAKE) _check-container
_check-container: test-image
	$(TEST_RUN) $(TEST_IMAGE) make check-host

# `make test` (the suite with its coverage floor) inside the container.
test-container:
	$(QUEUE) $(MAKE) _test-container
_test-container: test-image
	$(TEST_RUN) $(TEST_IMAGE) make test

# Which unit tests of one domain mutation proves redundant (research `test-pruning-method.md` §3.3):
# `make prune DOMAIN=jobs`. mutmut's trees stay in named volumes, one per domain and stage, so a
# repeat re-runs only what changed; the report lands in `.prune/<domain>/`. It edits no test.
# `FULL=1` mutates every line any test covers in the domain, not only the candidates' lines, and
# lists the surviving mutants by function and the owned tests that catch nothing (`.prune/<domain>-full/`).
DOMAIN ?=
FULL ?=
prune:
	@test -n "$(DOMAIN)" || { echo "DOMAIN is required:  make prune DOMAIN=<domain>" >&2; exit 2; }
	$(QUEUE) $(MAKE) _prune
_prune: test-image
	@mkdir -p .prune
	docker run --rm -v $(PRUNE_VOLUMES)-ctx:/state/ctx -v $(PRUNE_VOLUMES)-$(DOMAIN)-a:/state/a \
	    -v $(PRUNE_VOLUMES)-$(DOMAIN)-b:/state/b -v $(CURDIR)/.prune:/out \
	    $(TEST_IMAGE) python scripts/prune/run.py --domain $(DOMAIN) $(if $(FULL),--full)

# Which function each unit test aims at (its act target: the last src call in its body), ranked by
# tests per function, with fan-out and complexity (research `test-merge-and-complexity.md` §2). The
# coverage contexts are `make prune`'s, in the same volume, so a run after either one is cached.
# Output: `.lineage/index.json` and `.lineage/ranking.md`, generated and never committed.
lineage: test-image
	@mkdir -p .lineage
	$(QUEUE) docker run --rm -v $(PRUNE_VOLUMES)-ctx:/state/ctx -v $(CURDIR)/.lineage:/out \
	    -e LINEAGE_REV=$$(git rev-parse HEAD) -e LINEAGE_DIRTY=$$(git status --porcelain -- src tests | wc -l | tr -d ' ') \
	    $(TEST_IMAGE) python scripts/lineage/build.py

# Every function changed against `git merge-base main HEAD` (the working tree included): complexity,
# branches, statements, fan-out and IO kinds before and after, and its tests from the last
# `make lineage`. Host, ~2 s. It reports and never fails: as a gate it would have stopped 7 of
# the 16 src commits among the last 30 (research §4 addendum). BASE=<ref> compares to another ref.
BASE ?=
change-report:
	uv run python scripts/lineage/check.py $(if $(BASE),--base $(BASE))

# Every gate except the test suite: the fast half of `check`, for iterating. Done is still `check`.
check-fast: guard preset lint typecheck archlint spell deps

# The same run, scoped to the two layers worth reading a report about, with no floor.
# `make test` is the gate; this is for looking.
cov:
	rm -f .coverage .coverage.*
	uv run coverage run --source=src/a2kay/routers,src/a2kay/services -m pytest -n auto --dist loadgroup -q -p no:cov
	uv run coverage combine -q
	uv run coverage report

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

typecheck:
	uv run pyrefly check src tests

# Architectural layering lint (import-linter). Enforces a2kay's own import layering
# in `pyproject.toml` `[tool.importlinter]`: core & routers never import the
# composition root, and core stays below the verb surface. Config-driven, so no
# inline suppressions needed.
archlint:
	uv run lint-imports

# Ranking quality of `find(text=...)`: nDCG@10, Recall@20, MRR and latency per query
# category over a fictional bilingual vault (`tests/retrieval_eval/`). Warm: it embeds
# every chunk first, so it loads the embedding model (~1 min). Not part of `check` —
# only its 5-query cold smoke test is. Report: `.eval/retrieval/report.{md,json}`;
# the committed baseline is `docs/research/retrieval-eval-baseline.md`.
eval-retrieval:
	uv run python -m tests.retrieval_eval --out-dir .eval/retrieval

# Definition of Done — the full gate across the whole codebase, no carve-outs.
# The shelf's gate (`guard lint typecheck spell deps test`) plus a2kay's own `archlint`.
# Fast, deterministic tools first; tests last. See AGENTS.md §1.
# `make check` runs inside the container when Docker answers and the shelf clone is found: the
# macOS host scans every process start, so the same gate takes ~5x longer there (64 s against
# ~340 s, 2026-10-10). In CI (`CI` set), which already runs in a container, it runs in place.
# `A2KAY_HOST_CHECK=1 make check`, or `make check-host`, forces the host.
check:
	@if [ -z "$$CI" ] && [ -z "$$A2KAY_HOST_CHECK" ] && [ -n "$(SHELF_CLONE)" ] && docker info >/dev/null 2>&1; then \
	    $(MAKE) check-container; else $(MAKE) check-host; fi

check-host: guard preset blueprint lint typecheck archlint spell deps test test-model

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
# but the real vault is single-owner (the owner lock) and read-only per AGENTS.md §2.
# This makes a throwaway copy of the vault markdown + `.a2kay/` portable config. The
# derived stores are NOT copied — they live under config_root, not the vault, and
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

# Typos across code, docstrings, specs and docs. Config (skips + the words we mean on
# purpose) is `[tool.codespell]`.
spell:
	uv run codespell src tests docs openspec README.md AGENTS.md CLAUDE.md Makefile

# Dependency hygiene: declared-but-unused, used-but-undeclared, and used-via-transitive.
# The shelf runs this per package; a2kay is one package, so it runs once over `src`.
# --known-first-party silences the src-layout self-import DEP003 noise. It found three
# dead declarations on its first run (python-frontmatter, httpx, typer), which is the
# whole point: a dependency nobody imports is one nobody maintains.
# First, uv.lock must match pyproject.toml: `uv run` and `uv sync --frozen` never notice a stale
# lock. The test image sets UV_FROZEN (which skips the check) and UV_NO_SOURCES (which hides the
# shelf git sources the lock names), so both are unset for it.
deps:
	env -u UV_FROZEN -u UV_NO_SOURCES uv lock --check
	uv run deptry src --known-first-party a2kay

# The linter preset, as a gate. Copied verbatim from the shelf: it resolves the shelf
# clone itself, and fails on any difference from the shared preset not declared, with a
# reason, in `[tool.shelf-preset]`. Exit 2 (guard not found) is never a pass.
preset:
	@g=tools/preset_drift.py; \
	 [ -f "$$g" ] || g="$${SHELF_HOME:-../shelf}/tools/preset_drift.py"; \
	 [ -f "$$g" ] || g="$$HOME/Workspaces/shelf/tools/preset_drift.py"; \
	 if [ -f "$$g" ]; then python3 "$$g" --repo .; \
	 else echo "preset: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi

# The shelf's blueprint, as a gate: re-checks the per-commit checkpoints that
# docs/blueprint/ reports. Copied verbatim from the shelf. Exit 2 is never a pass.
blueprint:
	@s=packages/blueprint/src; \
	 [ -d "$$s/blueprint" ] || s="$${SHELF_HOME:-../shelf}/packages/blueprint/src"; \
	 [ -d "$$s/blueprint" ] || s="$$HOME/Workspaces/shelf/packages/blueprint/src"; \
	 if [ -d "$$s/blueprint" ]; then PYTHONPATH="$$s" python3 -m blueprint check --repo . --gate; \
	 else echo "blueprint: shelf clone not found (set SHELF_HOME) -- CANNOT VERIFY, not a pass" >&2; exit 2; fi
