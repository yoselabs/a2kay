# resource-retrieval Specification

## Purpose
Attachments reach a client without ever crossing the tool-call boundary as inline bytes. A `resource_link` names an attachment, `fetch_resource` resolves it to bytes under an explicit wire ceiling, and no attachment above that ceiling crosses the wire at all — so a large binary is a bounded, refusable request instead of a context blowout.

## Requirements
### Requirement: a resource_link names an attachment without transferring bytes

The system SHALL define a `resource_link` value carrying an addressing `uri`, the attachment `name`, its `media_type`, and its `size`, and no bytes. The uri SHALL use the scheme `kay://attachment/{type}/{id}/{name}`, addressing the same `(type, id, name)` key the download verb resolves. A resource_link is a durable handle: it remains valid for later out-of-band retrieval even when the bytes are too large to cross the wire.

#### Scenario: a resource_link addresses an attachment by uri

- **GIVEN** entity `(type="call", id="c1")` with attachment `mic.wav`
- **WHEN** a resource_link for it is produced
- **THEN** its `uri` is `kay://attachment/call/c1/mic.wav` and it carries `name`, `media_type`, and `size` but no bytes

### Requirement: fetch_resource resolves a resource_link to bytes under the wire ceiling

The system SHALL expose an agent-facing `fetch_resource(uri)` tool that resolves a `kay://attachment/{type}/{id}/{name}` uri to the attachment bytes, applying the same vault-boundary check as download before any read. `fetch_resource` SHALL enforce the wire byte ceiling (below): an attachment at or under the ceiling returns its bytes; an attachment over the ceiling is refused, not streamed.

#### Scenario: fetch_resource returns bytes for an in-bounds attachment

- **GIVEN** a resource_link uri for an attachment at or under the wire ceiling
- **WHEN** `fetch_resource(uri)` is called
- **THEN** it returns the attachment bytes
- **AND** a uri whose path escapes the vault is refused with `attachment_out_of_bounds`

### Requirement: no attachment over the wire ceiling crosses the wire

The system SHALL enforce a 1 MiB wire ceiling at the single point where attachment bytes are emitted, covering both `entity.download(format="bytes")` and `fetch_resource`. An attachment larger than the ceiling SHALL be refused with `attachment_too_large_for_wire`, whose `details` carry the `size`, the `limit`, the attachment `uri`, and a hint pointing at `format="link"` plus out-of-band retrieval. Refusal is by effect category `policy`.

#### Scenario: an over-ceiling download is refused with a pointer to the link

- **GIVEN** an entity attachment larger than 1 MiB
- **WHEN** `entity.download(type, id, name, format="bytes")` is called
- **THEN** it is refused with `attachment_too_large_for_wire`, carrying `size`, `limit`, `uri`, and a hint to use `format="link"`

#### Scenario: download with format=link returns a resource_link instead of bytes

- **GIVEN** an entity attachment of any size
- **WHEN** `entity.download(type, id, name, format="link")` is called
- **THEN** it returns a resource_link for the attachment and no bytes

