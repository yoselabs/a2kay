# attachment-pipeline Specification

## Purpose
Converting a stored attachment to markdown, so a binary a human dropped in becomes text an agent can read. Dispatch is opinionated per format with no configuration surface, and a conversion that is not high fidelity says so inline in the output rather than passing itself off as faithful. The conversion itself is substrate, not domain: it lives in a standalone package the shelf owns, and a2kay only dispatches to it.

## Requirements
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

### Requirement: Document conversion is provided by a standalone package

Document→markdown conversion SHALL be provided by the standalone `convert-md` package (its engine
adapters, fidelity grader, and fallback-chain dispatcher), and that package SHALL NOT import any
`a2kay` module. a2kay SHALL depend on `convert-md` for the conversion mechanism and SHALL retain
only the stub-presentation policy (`render_stub_body`, which prepends a fidelity callout for the
ADR-0021 stub format). Observable conversion behavior and the stub contract are unchanged.

#### Scenario: the conversion package has no a2kay dependency

- **WHEN** the `convert-md` package source is scanned for imports
- **THEN** it imports no `a2kay` module

#### Scenario: a2kay renders the stub via its own policy

- **WHEN** a conversion returns a non-`high` fidelity result
- **THEN** a2kay's `render_stub_body` prepends the fidelity callout to the converted markdown

#### Scenario: conversion behavior is unchanged

- **WHEN** a supported document is converted through a2kay
- **THEN** it produces the same markdown + fidelity result as before the extraction

