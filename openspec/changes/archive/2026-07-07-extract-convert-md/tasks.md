## 1. Scaffold the workspace + package

- [x] 1.1 Create `packages/convert-md/pyproject.toml` (name `convert-md`, hatchling, owns the
  conversion deps: docling, pypandoc-binary, markitdown, python-pptx, trafilatura, readability-lxml,
  html2text, openpyxl) with `src/convert_md` as the wheel package.
- [x] 1.2 Add to root `pyproject.toml`: `[tool.uv.workspace] members = ["packages/*"]`,
  `[tool.uv.sources] convert-md = { workspace = true }`, and `"convert-md"` in a2kay dependencies.
  Remove the relocated conversion deps from a2kay's dependency list. Keep the `[tool.uv]` typer
  override at root.
- [x] 1.3 `uv sync`; confirm `convert-md` installs editable and `import convert_md` works.

## 2. Move the mechanism into the package

- [x] 2.1 Move `base.py`, `engines.py`, `fidelity.py`, `dispatch.py` → `packages/convert-md/src/
  convert_md/`; rewrite internal imports `a2kay.conversion.*` → `convert_md.*`.
- [x] 2.2 Write `packages/convert-md/src/convert_md/__init__.py` exporting the mechanism surface
  (`convert`, `fallback_chain_for`, `select_engine`, `grade`, `ConversionResult`, `ConversionError`,
  `ConversionEngine`, `Fidelity`, engine classes). **Not** `render_stub_body`.
- [x] 2.3 Move the mechanism tests to `packages/convert-md/tests/` (`test_dispatch` minus the
  `render_stub_body` case), retargeted to `convert_md`.

## 3. a2kay keeps the policy

- [x] 3.1 Move `render_stub_body` into `services/projection.py`; update it to import `convert` +
  `ConversionResult` from `convert_md`. Delete `src/a2kay/conversion/`.
- [x] 3.2 Retarget `tests/services/test_projection.py` (and the moved `render_stub_body` case) to
  import `ConversionResult` from `convert_md`; keep the `render_stub_body` test in a2kay.

## 4. Guard the boundary + verify

- [x] 4.1 Add a package test asserting `convert_md` imports **no** `a2kay.*` module (AST scan of the
  package source) — the invariant that keeps it reusable.
- [x] 4.2 Wire the package's tests into a2kay's `make check` (or `make test`) so they run — no
  silent coverage loss.
- [x] 4.3 Manually run one real conversion (a small `.docx` via pandoc) to confirm the dep move
  resolves; note the docling/pdf path stays opt-in.
- [x] 4.4 `make check` green (a2kay suite + convert-md suite); `convert(path)` behavior unchanged.
