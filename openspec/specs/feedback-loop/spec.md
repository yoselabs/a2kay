# feedback-loop Specification

## Purpose
A `feedback` write verb on the MCP surface, so an agent that hits a rough edge can report it in the moment instead of the friction being lost. Feedback persists as indexer-skipped markdown under `.a2kay/feedback/` — not an ontology entity, never indexed, never in stats — and auto-correlates a recent audit-log window so a report arrives with the calls that produced it. Retrieval is CLI-only via `admin.feedback_list`.

## Requirements

### Requirement: MetaRouter exposes a `feedback` write verb on the MCP surface

The system SHALL expose a `meta.feedback` write verb on `MetaRouter`, agent-facing as the MCP
tool `feedback` (CLI `a2kay meta feedback`). It SHALL accept `situation` (string, required),
`friction` (string, required), `suggestion` (string, optional), and `kind` (string, default
`ux`), and SHALL persist one feedback record. The verb SHALL be `@audited("meta.feedback")` and
SHALL run inside the single write scope like every other vault write. Its description SHALL tell
an agent to call it when a tool or response was unhandy, confusing, or missing. The result SHALL
be `{id, kind, ts, source_tool}`, where `id` identifies the record; it SHALL carry no path.

#### Scenario: agent reports friction

- **WHEN** an agent calls `feedback(situation="linking two notes", friction="the tool wanted a full address, not a name", suggestion="accept a title")`
- **THEN** one feedback record is persisted
- **AND** the call is recorded once in the audit log as `verb="meta.feedback"`
- **AND** the result carries the record's `id` and no path

#### Scenario: feedback is on the agent MCP surface

- **WHEN** the MCP tools are listed
- **THEN** `feedback` is present

#### Scenario: minimal call omits optional fields

- **WHEN** `feedback(situation="…", friction="…")` is called with no `suggestion` and no `kind`
- **THEN** the record is persisted with `kind="ux"` and no suggestion
- **AND** the call does not raise

### Requirement: Feedback persists as indexer-skipped markdown under `.a2kay/feedback/`

The system SHALL persist each feedback record as one markdown file at `.a2kay/feedback/<ts>-<slug>.md` inside the vault, with the structured envelope in YAML frontmatter and the prose plus embedded audit trail in the body. The file SHALL be git-committable vault content (not a derived-root artifact). Filenames SHALL be unique even for two reports within the same second.

#### Scenario: a feedback file is written to the feedback dir

- **WHEN** `meta.feedback(...)` succeeds
- **THEN** a new `.a2kay/feedback/<ts>-<slug>.md` file exists
- **AND** its frontmatter carries the report envelope and its body carries the prose

#### Scenario: two reports in the same second do not collide

- **WHEN** two `meta.feedback(...)` calls resolve to the same timestamp and slug
- **THEN** the two files have distinct paths and neither overwrites the other

### Requirement: Feedback is not an ontology entity and is excluded from indexing

The system SHALL NOT treat feedback files as ontology entities. Feedback files SHALL be excluded from the graph index and the search index (the same class of exclusion applied to `*.distilled.md` overlays). A `meta.feedback` write SHALL NOT re-index the graph, SHALL NOT update search, and SHALL NOT publish a `ChangeEvent`. Feedback SHALL NOT appear in `intro`, `graph.query`, `search`, or graph stats.

#### Scenario: writing feedback does not touch the graph or search

- **WHEN** `meta.feedback(...)` is called
- **THEN** the graph index is not rebuilt and the search index is not updated
- **AND** no `ChangeEvent` is published for the feedback file

#### Scenario: feedback does not surface as knowledge

- **GIVEN** feedback files exist under `.a2kay/feedback/`
- **WHEN** `graph.query`, `search`, or `intro` stats are computed
- **THEN** no feedback file appears in the results or counts

### Requirement: Feedback auto-correlates a recent audit-log window

The system SHALL, at feedback-write time, read a recent window of audit entries for the current `instance` (bounded by a recent time span and a row cap) from the tail of the audit log — the current `audit.jsonl`, and the newest rotated file when the window reaches back into it — and embed them into the feedback body as a compact, human-readable trail (verb, result, latency). The embedded rows SHALL carry only already-redacted audit fields (no bodies, no un-redacted args). When the audit log is empty or disabled the feedback SHALL still be written, with an empty trail.

#### Scenario: recent activity is attached as the story

- **GIVEN** several verb calls were recorded in the audit log just before
- **WHEN** `meta.feedback(...)` is called
- **THEN** the stored feedback body contains a trail of those recent verb/result rows

#### Scenario: no audit history still writes feedback

- **GIVEN** the audit log has no rows for the instance (or auditing is disabled)
- **WHEN** `meta.feedback(...)` is called
- **THEN** the feedback file is written with an empty trail and the call does not raise

#### Scenario: the trail carries no un-redacted payloads

- **WHEN** the audit trail is embedded into a feedback file
- **THEN** it contains no entity bodies or frontmatter payloads (only the audit log's already-redacted fields)

### Requirement: Feedback envelope carries a portable `source_tool`

The system SHALL record on every feedback file a `source_tool` field (default `"a2kay"`) alongside `instance`, `a2kay_version`, `ts`, and `kind`, so the record is self-describing and the pattern is reusable by other producers later.

#### Scenario: default source_tool

- **WHEN** `meta.feedback(...)` is called within a2kay
- **THEN** the stored record's `source_tool` is `"a2kay"`
- **AND** the record also carries `instance`, `a2kay_version`, `ts`, and `kind`

### Requirement: `admin.feedback_list` retrieves feedback CLI-only

The system SHALL expose a `admin.feedback_list` read verb, CLI-only (`surfaces=("cli",)`, absent from the MCP surface), that lists stored feedback filtered by `kind`, `source_tool`, and `since`, most-recent first. It SHALL read the `.a2kay/feedback/` folder only and never mutate.

#### Scenario: list filters by kind

- **GIVEN** feedback files of kinds `ux` and `bug` exist
- **WHEN** `admin.feedback_list(kind="bug")` is called
- **THEN** only the `bug` records are returned, most-recent first

#### Scenario: feedback_list is not on the MCP surface

- **WHEN** the MCP-visible tools are enumerated
- **THEN** `feedback_list` is absent
