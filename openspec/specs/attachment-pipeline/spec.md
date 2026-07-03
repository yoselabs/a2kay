# attachment-pipeline Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Uploaded source binaries land in raw

The system SHALL, on `entity.upload(..., attachment_role="source")`, store the binary under the parent entity's folder at `raw/<filename>`. The paired stub `.md` lives at `raw-md/<basename>.md`. The binary file is NOT graph-indexed itself; the stub is.

#### Scenario: Source xlsx upload

- **GIVEN** project P136 exists at `Projects/136-a2kay/`
- **WHEN** `entity.upload(parent_kind="project", parent_id="136", file=<bytes>, filename="estimate.xlsx", attachment_role="source")` is called
- **THEN** `Projects/136-a2kay/raw/estimate.xlsx` contains the binary
- **AND** `Projects/136-a2kay/raw-md/estimate.md` exists with frontmatter `attachment: ../raw/estimate.xlsx, attachment_role: source, kind: raw_signal, parent: 136`

### Requirement: Uploaded export binaries land in artifacts

The system SHALL, on `entity.upload(..., attachment_role="export")`, store the binary at `artifacts/<filename>` with paired stub at `artifacts-md/<basename>.md`. Frontmatter `attachment_role: export, kind: artifact`.

#### Scenario: Export pptx upload

- **WHEN** `entity.upload(parent_kind="project", parent_id="136", file=<bytes>, filename="deck.pptx", attachment_role="export")` is called
- **THEN** `Projects/136-a2kay/artifacts/deck.pptx` exists with the binary
- **AND** `Projects/136-a2kay/artifacts-md/deck.md` exists with `attachment_role: export`

### Requirement: Conversion uses opinionated per-format dispatch (no config)

The system SHALL select the conversion engine per source format in code (`conversion/dispatch.py` — `select_engine(path)` + `fallback_chain_for(path)`), with NO user-facing `conversion.yml`. The dispatch table (ADR 0021 / R142) is: pdf → docling; docx → pandoc `--track-changes=all`; pptx → markitdown + python-pptx notes pass; xlsx → markitdown; html → trafilatura; legacy `.doc/.ppt/.xls` → LibreOffice headless normalize then re-dispatch. On a format's primary-engine failure the system SHALL walk that format's fallback chain. All default-path engines are HARD dependencies (no optional extras in v0.1); AGPL/GPL engines (pymupdf4llm, marker) are excluded from the default chain on license grounds. The conversion result MUST carry `body_markdown`, `fidelity ∈ {high, partial, failed}`, `lost`, `warnings`, and `engine` (identifier + version). The conversion always runs server-side.

#### Scenario: Format selects its opinionated engine

- **WHEN** an xlsx is uploaded
- **THEN** `select_engine` routes it to markitdown
- **AND** the resulting stub's frontmatter `conversion.engine` records the engine identifier + version (e.g. `markitdown@<ver>`)

#### Scenario: Primary engine failure walks the fallback chain

- **GIVEN** docling fails on a particular PDF
- **WHEN** the conversion runs
- **THEN** the system attempts the next engine in the pdf fallback chain before declaring `failed`

#### Scenario: No reconvert verb

- **GIVEN** an entity whose attachment was converted with an older engine version
- **WHEN** a caller looks for a way to re-run conversion
- **THEN** there is no `entity.reconvert` or `entity.convert_inline` verb (reconversion is a future migration script, not a runtime verb)

### Requirement: Conversion result drives stub frontmatter

The system SHALL, after `ConversionEngine.convert(...)` returns, write the stub `.md` with frontmatter including a `conversion` block: `engine`, `fidelity`, `lost`, `warnings`, `converted_at` (ISO 8601 UTC). The body MUST contain the engine's `body_markdown` output.

#### Scenario: Partial fidelity recorded

- **GIVEN** a complex xlsx with pivot tables that markitdown flattens
- **WHEN** the conversion runs
- **THEN** the stub's frontmatter has `conversion.fidelity: partial, conversion.lost: ["tables", ...], conversion.warnings: ["page 3 pivot table flattened"]`

### Requirement: Non-high fidelity surfaces inline callout

The system SHALL, when writing a stub with `conversion.fidelity != "high"`, prepend an Obsidian-compatible callout to the body: `> [!warning] Conversion fidelity: <fidelity>` followed by an indented bullet list of `lost` items. Users see the warning in Obsidian, claude.ai (Markdown), and grep alike.

#### Scenario: Partial-fidelity body opens with callout

- **GIVEN** conversion fidelity is `partial` with `lost=["tables", "headers"]`
- **WHEN** the stub is written
- **THEN** the stub body begins with `> [!warning] Conversion fidelity: partial\n> - Lost: tables, headers`

### Requirement: Failed conversion still produces entity

The system SHALL produce a stub `.md` even when conversion fails. The stub has `conversion.fidelity: failed`, `conversion.warnings` listing the failure reason, and an empty (or `_failed_to_convert_` marker) body. The entity remains searchable by filename + frontmatter.

#### Scenario: PDF conversion failure

- **GIVEN** docling fails on a PDF (e.g., encrypted)
- **WHEN** the upload completes
- **THEN** the stub exists with `conversion.fidelity: failed, conversion.warnings: ["encrypted_pdf", ...]`
- **AND** the entity is listed in `entity.list(kind="raw_signal")`

### Requirement: attachment_role distinguishes source from export semantics

The system SHALL enforce that `attachment_role="source"` means the binary is canonical and the .md is lossy view (RawSignal), while `attachment_role="export"` means the .md is canonical and the binary is exported view (Artifact). On `entity.update` to a stub:
- If `attachment_role=source`, body edits are warn-class (the binary remains truth)
- If `attachment_role=export`, body edits are normal (re-export job may be triggered)

#### Scenario: Editing source stub body warns

- **GIVEN** a stub with `attachment_role: source` exists
- **WHEN** `entity.update(kind="raw_signal", id="r1", body="<new body>")` is called
- **THEN** the call succeeds (warn-class, not block)
- **AND** the warning reason includes `source_stub_body_edited`

### Requirement: Binaries kept after conversion by default

The system SHALL retain the binary file alongside its converted stub indefinitely by default. A future per-instance config knob MAY enable purge-after-N-days, but v0.1 ships with retention-forever.

#### Scenario: Binary preserved after conversion

- **GIVEN** an xlsx was uploaded and converted yesterday
- **WHEN** the system runs through normal operation
- **THEN** the original `raw/<filename>.xlsx` file remains on disk

