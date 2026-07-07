## Why

The micro-software audit (`add-micro-software-strategy`) chose `convert-md` as the first
`packages/` pilot: it is the cleanest extraction in the tree — **zero a2kay-domain coupling**, the
biggest external reuse (everyone wants doc→markdown with fallback), and it needs no error-taxonomy
decoupling. Extracting it stands up the `packages/` uv-workspace and validates the policy/mechanism
split that every later extraction follows, at the lowest possible blast radius (one consumer:
`services/projection.py`).

The audit's rule for this boundary: **the package owns the mechanism; a2kay keeps the policy.** The
conversion *mechanism* — the engine adapters, the fidelity grader, and the walk-the-fallback-chain
dispatcher (incl. LibreOffice legacy normalization) — is generic. The one a2kay-specific piece is
`render_stub_body` (it prepends an Obsidian-compatible fidelity callout for a2kay's *stub* format,
ADR 0021) — presentation policy, which stays in a2kay.

## What Changes

- **Create `packages/convert-md/`** as a uv-workspace member holding `base`, `engines`, `fidelity`,
  and `dispatch` (renamed `a2kay.conversion.*` → `convert_md.*`, zero a2kay imports). Public surface:
  `convert`, `fallback_chain_for`, `select_engine`, `grade`, `ConversionResult`, `ConversionError`,
  `ConversionEngine`, `Fidelity`, and the engine classes. Ships R142's default chains.
- **Migrate the heavy conversion dependencies** (docling, pypandoc-binary, markitdown, python-pptx,
  trafilatura, readability-lxml, html2text, openpyxl, torch) from a2kay's `pyproject.toml` to
  `convert-md`'s. a2kay depends on `convert-md` (which pulls them transitively).
- **Set up the uv workspace**: root `[tool.uv.workspace] members = ["packages/*"]` and
  `[tool.uv.sources] convert-md = { workspace = true }`; add `convert-md` to a2kay's dependencies.
- **a2kay keeps the policy**: `render_stub_body` moves next to its sole consumer
  (`services/projection.py`), which now imports `convert` + `ConversionResult` from `convert_md`.
  Delete the `a2kay/conversion/` package.
- **Tests**: the mechanism tests (`test_dispatch`, engine/fidelity) move to
  `packages/convert-md/tests/`; the `render_stub_body` + projection tests stay in a2kay (retargeted
  to `convert_md` for the `ConversionResult` type).

## Capabilities

### Modified Capabilities
- `attachment-pipeline`: document→markdown conversion is now provided by the standalone `convert-md`
  package (mechanism); a2kay owns only the stub-presentation policy (`render_stub_body`). No change
  to observable conversion behavior or the ADR-0021 stub contract.

## Impact

- **Code**: new `packages/convert-md/**` (moved from `src/a2kay/conversion/`); `services/projection.py`
  (imports from `convert_md`; hosts `render_stub_body`); `pyproject.toml` (workspace + sources + dep
  move); delete `src/a2kay/conversion/`.
- **Tests**: move `tests/conversion/` mechanism tests into the package; keep the `render_stub_body`
  case + `tests/services/test_projection.py` in a2kay (import `ConversionResult` from `convert_md`).
- **Dependencies**: no *new* third-party deps; the conversion deps relocate from a2kay to convert-md.
  The `typer` override note in `[tool.uv]` moves with docling to convert-md's pyproject.
- **Build/verify**: `uv sync` must resolve the workspace; `convert-md` importable with no `a2kay`
  import; `make check` green (a2kay suite + convert-md suite).
- **Sequencing**: first `packages/` member; unblocks the "graduate to own repo on 2nd consumer"
  path. Lands after `fix-substrate-bugs`.
- **Out of scope (non-goals)**: no behavior change to conversion; no new engines; no `conversion.yml`
  runtime knob (chains stay code-level defaults in the package); not publishing convert-md to PyPI or
  its own repo yet (workspace-in-repo until a real second consumer).
