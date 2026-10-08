# resource-retrieval Specification

## Purpose
Attachments reach a client without ever crossing the tool-call boundary as inline bytes. A `resource_link` names an attachment, `fetch_resource` resolves it to bytes under an explicit wire ceiling, and no attachment above that ceiling crosses the wire at all — so a large binary is a bounded, refusable request instead of a context blowout.

## Requirements

### Requirement: An attachment link names an attachment by ref and name

The system SHALL define an attachment link carrying the owning entity's `ref` (`type/id`), the
attachment `name`, its `media_type`, and its `size`, and no bytes. `(ref, name)` is the durable
handle: it remains valid for later retrieval through `attachment` even when the bytes are too
large to cross the wire. The link SHALL carry no `kay://` URI and no path.

#### Scenario: a link addresses an attachment by ref and name

- **GIVEN** entity `call/c1` with attachment `mic.wav`
- **WHEN** a link for it is produced
- **THEN** it carries `ref="call/c1"`, `name="mic.wav"`, `media_type` and `size`, and no bytes, URI or path

### Requirement: No attachment over the wire ceiling reaches an agent

The system SHALL enforce a 1 MiB wire ceiling at the single point where attachment bytes are
emitted to an MCP caller, the `attachment` tool with `format="bytes"`. An attachment larger than
the ceiling SHALL be refused with `attachment_too_large`, whose `details` carry the `size`, the
`limit`, the `ref` and the `name`, and whose hint points at `format="link"`. The internal job
spoke is not the agent wire; a job reading an attachment is bounded by the attachment store cap
instead.

#### Scenario: an over-ceiling bytes request is refused with a pointer to the link

- **GIVEN** an entity attachment larger than 1 MiB
- **WHEN** `attachment(ref, name, format="bytes")` is called over MCP
- **THEN** it is refused with `attachment_too_large`, carrying `size`, `limit`, `ref`, `name`, and a hint to use `format="link"`

#### Scenario: format=link returns a link instead of bytes

- **GIVEN** an entity attachment of any size
- **WHEN** `attachment(ref, name, format="link")` is called
- **THEN** it returns the attachment link and no bytes

### Requirement: The attachment tool returns an attachment's bytes or its link

The system SHALL expose an agent-facing `attachment(ref, name?, format="bytes")` tool.
With `name` it selects that attachment; without it, the sole attachment, else it fails
`ambiguous_attachment`; with none matching, `no_attachment`. The resolved location SHALL be
boundary-checked before any read. `format="bytes"` returns the bytes under the wire ceiling;
`format="link"` returns the attachment link.

#### Scenario: attachment returns bytes for an in-bounds attachment

- **GIVEN** entity `call/c1` with a 200 KB attachment `mic.wav`
- **WHEN** `attachment(ref="call/c1", name="mic.wav")` is called
- **THEN** it returns the bytes with `name` and `media_type`

#### Scenario: an unnamed request on a multi-attachment entity is ambiguous

- **GIVEN** an entity with two attachments
- **WHEN** `attachment(ref=...)` is called with no `name`
- **THEN** it fails with `ambiguous_attachment` listing both names

### Requirement: A text attachment reads by lines

`attachment(ref, name?, format="text", lines?)` SHALL return a text attachment (`text/*`,
`application/json`, `application/x-ndjson`) decoded as UTF-8: the lines `lines` names (`"A-B"`, or
`"A"` for line A on; line 1 when absent), cut to at most 64 KiB of whole lines, always at least
one. The result SHALL carry `text`, `lines` (the range returned, `"A-B"`) and `line_count` (the
file's lines), so a caller continues from the line after the range. It SHALL work at any size up
to the attachment store cap, since only the window crosses the wire. An attachment of another
media type, or one that does not decode as UTF-8, SHALL fail `invalid_argument` naming
`format="bytes"`. A `lines` that is not a range of positive integers, or that starts past the
last line, SHALL fail `invalid_argument`.

#### Scenario: A 2 MB CSV reads in windows

- **GIVEN** an attachment `data.csv` of 2 MB, 40,000 lines
- **WHEN** `attachment(ref=…, name="data.csv", format="text")` is called
- **THEN** it returns lines 1 to N as text, under 64 KiB, with `lines == "1-N"` and `line_count == 40000`
- **AND** `attachment(…, format="text", lines="N+1-40000")` returns the next window

#### Scenario: A binary attachment is not text

- **WHEN** `attachment(ref=…, name="mic.wav", format="text")` is called
- **THEN** it fails `invalid_argument`, naming `format="bytes"`
