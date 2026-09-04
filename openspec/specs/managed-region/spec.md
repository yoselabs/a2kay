# managed-region Specification

## Purpose
A marker-delimited region of a markdown file that machines own and rewrite idempotently, while the human prose around it is preserved untouched. Markers appearing inside the content cannot corrupt the region, which is what makes it safe to point a generator at a file a person also edits.

## Requirements
### Requirement: an idempotent, prose-preserving managed region between markers

The system SHALL provide a marker-agnostic managed-region primitive
(`a2kay.core.managed_region.replace_region`) that writes machine-owned content between a caller-supplied
start marker and end marker inside a larger document, preserving any human prose outside the markers.
The primitive SHALL be idempotent (re-running with the same content yields identical output — the region
is replaced, never stacked) and SHALL guarantee exactly one start/end marker pair.

#### Scenario: the region is appended when absent

- **WHEN** the document contains no marker pair
- **THEN** a single region (start marker, content, end marker) is appended after the existing prose
- **AND** the prose above it is left intact

#### Scenario: existing region content is replaced in place, prose preserved

- **WHEN** the document already contains a start…end marker pair
- **THEN** only the content between the markers is replaced
- **AND** the text before the start marker and after the end marker is left byte-for-byte intact

#### Scenario: re-running with identical content is a no-op on structure

- **WHEN** the primitive runs twice with the same content
- **THEN** the output of the second run equals the output of the first
- **AND** the document contains exactly one start marker and one end marker

### Requirement: markers embedded in content cannot corrupt the region

When the caller supplies an escape function, the managed-region primitive SHALL neutralize any start or
end marker that appears inside the content *before* writing it, so content that happens to contain the
marker text cannot introduce a second (corrupting) marker pair. The escape format is the caller's policy;
the primitive only guarantees the neutralized content is written.

#### Scenario: an embedded end marker is neutralized

- **WHEN** the content passed to the primitive itself contains the end marker text and an escape function is supplied
- **THEN** the written region contains exactly one real start/end pair
- **AND** the embedded marker is neutralized (not treated as the region terminator)

