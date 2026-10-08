## ADDED Requirements

### Requirement: A JSON-lines file is attached as ndjson

A file named `*.jsonl` or `*.ndjson`, attached with no declared media type, SHALL be stored as
`application/x-ndjson`, and the media-type allowlist SHALL accept `application/x-ndjson`.

#### Scenario: A jsonl file attaches without a declared type

- **WHEN** `entities.jsonl` is attached to an entity with no `media_type`
- **THEN** the attachment is stored with `media_type` `application/x-ndjson`
