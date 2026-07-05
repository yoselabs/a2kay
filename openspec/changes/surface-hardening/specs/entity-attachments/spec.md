## MODIFIED Requirements

### Requirement: download is node-scoped, named, and format-shaped

The system SHALL, on `entity.download(type, id, name=None, format="bytes")`, return an attachment of that entity. With `name` it returns that attachment; without `name` it returns the sole attachment, or fails `ambiguous_attachment` when the entity has more than one. `format="bytes"` returns the raw bytes, subject to the 1 MiB wire ceiling — an attachment larger than the ceiling is refused with `attachment_too_large_for_wire` (carrying `size`, `limit`, `uri`, and a hint to use `format="link"`), never streamed. `format="link"` returns a `resource_link` (a durable `kay://attachment/{type}/{id}/{name}` handle carrying name, media_type, and size, no bytes) that a client resolves with `fetch_resource`. An entity with no matching attachment returns `no_attachment`.

#### Scenario: Download a named attachment

- **GIVEN** entity `(type="call", id="c1")` has attachments `mic.wav` and `system.wav`
- **WHEN** `entity.download(type="call", id="c1", name="mic.wav")` is called
- **THEN** the response contains the `mic.wav` bytes

#### Scenario: Ambiguous download without a name fails

- **GIVEN** an entity with two attachments
- **WHEN** `entity.download` is called with no `name`
- **THEN** it fails with `ambiguous_attachment`

#### Scenario: format=link returns a resource_link

- **WHEN** `entity.download(..., format="link")` is called
- **THEN** it returns a `resource_link` for the attachment (uri, name, media_type, size) and no bytes

#### Scenario: an over-ceiling bytes download is refused

- **GIVEN** an entity attachment larger than 1 MiB
- **WHEN** `entity.download(..., format="bytes")` is called
- **THEN** it is refused with `attachment_too_large_for_wire`, pointing at `format="link"`
