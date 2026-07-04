## MODIFIED Requirements

### Requirement: Download returns binary

The system SHALL, on `entity.download(kind, id, name=None, format="bytes")`, return the bytes of a raw attachment of the entity: the attachment named `name`, or the sole attachment when `name` is omitted (failing `ambiguous_attachment` when several exist). The resolved attachment path MUST be inside the vault root; a reference that escapes the vault (containing `..` or absolute) SHALL be refused with `attachment_out_of_bounds` rather than read. An entity with no matching attachment returns `no_attachment`. `format="bytes"` returns the bytes; `format="link"` is reserved and returns `not_implemented`.

#### Scenario: Download returns the source binary

- **GIVEN** entity `(kind="raw_signal", id="r1")` has an attachment `estimate.xlsx`
- **WHEN** `entity.download(kind="raw_signal", id="r1", name="estimate.xlsx")` is called
- **THEN** the response contains the xlsx bytes

#### Scenario: An out-of-vault attachment reference is refused

- **GIVEN** an entity whose attachment reference resolves outside the vault (e.g. `../../../../etc/passwd`)
- **WHEN** `entity.download` is called for it
- **THEN** it fails with `attachment_out_of_bounds` and no bytes are read
