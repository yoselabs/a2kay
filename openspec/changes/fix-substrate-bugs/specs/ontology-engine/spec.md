# ontology-engine Specification

## ADDED Requirements

### Requirement: Type-definition writes are crash-safe

The ontology store SHALL persist each type-definition `.yml` atomically — by writing to a temporary
file in the same directory, flushing and fsync-ing it, and then atomically replacing the target —
so that a crash or a concurrent reader never observes a partially-written or truncated definition.

#### Scenario: an interrupted write leaves the previous definition intact

- **WHEN** a type definition already exists on disk and a subsequent persist is interrupted before
  the replace step (the render raises mid-write)
- **THEN** the existing `.yml` on disk is unchanged and still parses

#### Scenario: a completed write replaces the file atomically

- **WHEN** a type definition is persisted
- **THEN** the target `.yml` reflects the full new content (never a partial file)
