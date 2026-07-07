# Design — extract convert-md (first packages/ pilot)

## The policy/mechanism line (where the boundary falls)

```
  MECHANISM → packages/convert-md/ (zero a2kay import)
    base.py      ConversionResult · ConversionEngine (Protocol) · ConversionError · Fidelity
    engines.py   Docling/Pandoc/Markitdown/Openpyxl/Trafilatura/Html2Text adapters (lazy heavy imports)
    fidelity.py  grade() — model-free yield/structure/garbage heuristic
    dispatch.py  convert() · fallback_chain_for() · select_engine() · LibreOffice legacy-normalize
                 ships R142's default per-format chains

  POLICY → stays in a2kay (services/projection.py)
    render_stub_body()  prepends an Obsidian `> [!warning]` fidelity callout for a2kay's STUB
                        format (ADR 0021). Presentation, not conversion → a2kay keeps it.
```

Evidence this boundary is real (not forced): `a2kay/conversion/{base,engines,fidelity,dispatch}.py`
already import only each other + external libs (verified — zero `a2kay.*` imports). The *only*
a2kay-specific symbol in the subtree is `render_stub_body`, and the *only* consumer is
`services/projection.py`. Clean seam → the pilot is safe.

## Decisions

- **Default chains ship in the package.** R142's picks (`pdf→docling`, `docx→pandoc→markitdown`, …)
  are sensible defaults, not a2kay quirks, so `convert-md` owns them as code-level defaults. No
  `conversion.yml`, no runtime knob (unchanged). a2kay calls `convert(path)` and gets the defaults.
  (If a future consumer needs different chains, the package exposes them for override — but we do
  not add that surface speculatively.)
- **Heavy deps move to the package.** docling/torch, pypandoc-binary, markitdown, python-pptx,
  trafilatura, readability-lxml, html2text, openpyxl relocate from a2kay's `pyproject.toml` to
  `convert-md`'s. a2kay pulls them transitively via the workspace dep. This shrinks a2kay's direct
  dependency surface to what its *domain* needs.
- **The `typer` override stays at the workspace root.** `[tool.uv] override-dependencies` is
  workspace-wide; docling (now in convert-md) still caps typer while a2kit (root) needs ≥0.25, so
  the override remains in the root `pyproject.toml`, not the package.
- **`render_stub_body` moves into `projection.py`** (its sole consumer) rather than a new module —
  7 lines, no reason for a standalone home. Its test moves to `tests/services/test_projection.py`.

## uv workspace layout

```
  a2kay/                       (workspace root)
    pyproject.toml             [tool.uv.workspace] members = ["packages/*"]
                               [tool.uv.sources] convert-md = { workspace = true }, a2kit = {path…}
                               dependencies += "convert-md"   ; heavy conversion deps REMOVED
    src/a2kay/…                (conversion/ deleted; projection.py imports convert_md)
    packages/
      convert-md/
        pyproject.toml         name=convert-md; owns the conversion deps
        src/convert_md/        base·engines·fidelity·dispatch·__init__ (from a2kay.conversion)
        tests/                 the moved mechanism tests
```

## Verification (the pilot must prove these)

1. `uv sync` resolves the workspace and installs `convert-md` editable into a2kay's env.
2. **Import-boundary guard**: `convert_md` imports no `a2kay.*` (grep/AST check in the package tests
   — the load-bearing invariant that makes it reusable).
3. `convert(path)` behaves identically (the moved `test_dispatch` suite passes unchanged except the
   `convert_md` import rename).
4. a2kay's `make check` stays green, and the package's own test suite runs (wire it into `make test`
   or a `make check` step so package tests are not silently skipped — no silent coverage loss).

## Risks

- **Test discovery**: package tests under `packages/convert-md/tests/` must actually run in CI/local
  `make check`; confirm `uv run pytest` discovers them (root `pyproject` testpaths or an explicit
  step) — the classic "extracted, then silently untested" trap.
- **docling/torch resolution** under the workspace: verify a `pdf` convert still works after the dep
  move (the opt-in docling test is skipped by default; run one real conversion manually to confirm
  the wheel resolves in the new package).
