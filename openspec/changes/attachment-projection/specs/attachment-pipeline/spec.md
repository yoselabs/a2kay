## MODIFIED Requirements

### Requirement: Conversion uses opinionated per-format dispatch (no config)

The system SHALL select the conversion engine per source format in code (`conversion/dispatch.py` — `select_engine(path)` + `fallback_chain_for(path)`), with NO user-facing `conversion.yml`. The dispatch table (ADR 0033 / R142) is: pdf → docling; docx → pandoc `--track-changes=all`; pptx → markitdown + python-pptx notes pass; xlsx → markitdown; html → trafilatura; legacy `.doc/.ppt/.xls` → LibreOffice headless normalize then re-dispatch. On a format's primary-engine failure the system SHALL walk that format's fallback chain. All default-path engines are HARD dependencies (no optional extras); AGPL/GPL/non-OSI engines (pymupdf4llm, marker, MinerU) are excluded from the default chain on license grounds. The conversion result MUST carry `body_markdown`, `fidelity ∈ {high, partial, failed}`, `lost`, `warnings`, and `engine` (identifier + version). Conversion is invoked by projection (attachment-projection), not by an upload verb, and always runs server-side in the sandboxed job runtime.

#### Scenario: Format selects its opinionated engine

- **WHEN** projection converts an xlsx attachment
- **THEN** `select_engine` routes it to markitdown
- **AND** the recorded `engine` is the engine identifier + version (e.g. `markitdown@<ver>`)

#### Scenario: Primary engine failure walks the fallback chain

- **GIVEN** docling fails on a particular PDF
- **WHEN** the conversion runs
- **THEN** the system attempts the next engine in the pdf fallback chain before declaring `failed`

#### Scenario: No reconvert verb

- **GIVEN** an entity whose attachment was converted with an older engine version
- **WHEN** a caller looks for a way to re-run conversion
- **THEN** there is no `entity.reconvert` or `entity.convert_inline` verb (re-projection is the scheduled backstop / re-attach, not a runtime reconvert verb)

### Requirement: Non-high fidelity surfaces inline callout

The system SHALL, when a projection's `fidelity != "high"`, prepend an Obsidian-compatible callout at the head of the entity's managed body region: `> [!warning] Conversion fidelity: <fidelity>` followed by an indented bullet list of `lost` items. Users see the warning in Obsidian, claude.ai (Markdown), and grep alike.

#### Scenario: Partial-fidelity region opens with callout

- **GIVEN** conversion fidelity is `partial` with `lost=["tables", "headers"]`
- **WHEN** projection writes the managed region
- **THEN** the region begins with `> [!warning] Conversion fidelity: partial\n> - Lost: tables, headers`

## REMOVED Requirements

### Requirement: Uploaded source binaries land in raw

**Reason**: The `entity.upload` verb is removed (ADR 0033). Attachments are first-class raw sidecars stored under the entity directory (entity-attachments), not a separate `raw/` + `raw-md/` stub-entity pair.
**Migration**: Ingest via `entity.create(type, file=bytes, attachment_name=...)`; the body is filled by projection (attachment-projection), not an upload stub.

### Requirement: Uploaded export binaries land in artifacts

**Reason**: The `entity.upload` verb is removed (ADR 0033); the `artifacts/` + `artifacts-md/` stub model is gone.
**Migration**: Attach exports via `entity.create/update(file=...)`; there is no upload role split — an attachment is stored on its entity.

### Requirement: Conversion result drives stub frontmatter

**Reason**: There is no upload stub entity. Conversion output fills the projecting entity's managed body region; status/engine/fidelity live in the entity's `projection` / `projection_status` frontmatter (attachment-projection), not a stub's `conversion` block.
**Migration**: Read projection status from `projection_status` (and `meta["projection"]` on read); there is no separate stub `.md`.

### Requirement: attachment_role distinguishes source from export semantics

**Reason**: The source/export stub-role model belonged to `upload`. Attachments carry a `role` on the entity (entity-attachments); body-vs-binary canonicality is expressed by whether the kind declares `projection` (projected body derived from a source attachment), not an upload role flag.
**Migration**: Declare `projection` on kinds whose body is derived from a source attachment; other attachments are plain sidecars.

### Requirement: Binaries kept after conversion by default

**Reason**: Retention is now a property of first-class attachments (entity-attachments), which are kept under the entity directory; there is no convert-then-maybe-purge upload flow.
**Migration**: Attachments persist with their entity; a future retention knob is a separate concern.

### Requirement: Failed conversion still produces entity

**Reason**: There is no upload stub entity to produce. A failed conversion is now recorded on the projecting entity itself (`projection_status: failed` + fidelity/warnings), which stays searchable — covered by attachment-projection's "Failed projection records status without losing the entity".
**Migration**: Read failure state from `projection_status` / `meta["projection"]`; the entity is the projecting entity, not a stub.
