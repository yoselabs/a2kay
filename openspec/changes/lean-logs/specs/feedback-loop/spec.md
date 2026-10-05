## MODIFIED Requirements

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
