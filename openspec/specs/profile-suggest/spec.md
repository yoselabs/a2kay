# profile-suggest Specification

## Purpose
a2kay exposes `meta.suggest_profile` — the promotion path for ADR 0016's declared kernel. It is the human-gated counterpart to profile-regen: regen writes the machine-owned overlay (`me.distilled.md`), while suggest proposes edits to the human-owned kernel (`Profile/me.md`) without ever mutating it. The verb assembles a deterministic, non-mutating proposal packet (the full current kernel plus identity signals from the graph) for the in-loop agent to draft a kernel edit from; the user approves and applies via a normal `entity.update`. It makes no LLM call, and degrades cleanly when no kernel exists yet.

## Requirements

### Requirement: suggest_profile returns a non-mutating proposal packet for the kernel

The system SHALL expose an agent-facing, read-only verb `suggest_profile` on the `meta` router that assembles a proposal packet for editing the profile kernel (`Profile/me.md`). The verb SHALL NOT create, update, move, or delete any entity and SHALL NOT write any file — it is pure read/assembly. The packet SHALL carry the current kernel body (full, untruncated), identity signals, and machine-readable guidance. The verb SHALL make no LLM call (deterministic: the same vault state yields the same packet).

#### Scenario: suggest_profile returns a typed packet and mutates nothing

- **GIVEN** a vault with a profile kernel and some activity
- **WHEN** `meta.suggest_profile` is called
- **THEN** it returns a typed proposal packet
- **AND** no entity is created, updated, moved, or deleted
- **AND** no file is written

#### Scenario: the kernel body is returned in full

- **GIVEN** a profile kernel whose body is longer than the intro truncation limit
- **WHEN** `meta.suggest_profile` is called
- **THEN** the packet's current kernel body equals the kernel file body in full (not truncated)

### Requirement: the packet surfaces deterministic identity signals

The proposal packet SHALL include identity signals derived deterministically from the graph: backlinks to the profile framed as identity projection (each resolved to its source kind/id/title), recently-touched entities, per-kind counts, and a staleness summary comparing the kernel's last-edit time against recent activity. These signals SHALL be assembled from existing stores (graph + vault files) with no new persisted state.

#### Scenario: backlinks to the profile are surfaced as identity projection

- **GIVEN** entities that link to the profile kernel
- **WHEN** `meta.suggest_profile` is called
- **THEN** the packet lists those referrers (kind/id) as identity-projecting backlinks

#### Scenario: recency and counts reflect the live graph

- **WHEN** `meta.suggest_profile` is called
- **THEN** the packet's recently-touched list and per-kind counts reflect the current graph

### Requirement: the packet directs application through entity.update without applying it

The proposal packet SHALL include guidance instructing the calling agent to draft prose enriching the kernel, present it to the user, and apply the approved edit via `entity.update(kind="profile", id="me", body=...)`. The verb SHALL NOT apply the edit itself and SHALL NOT mutate the kernel.

#### Scenario: guidance points at entity.update and the verb applies nothing

- **WHEN** `meta.suggest_profile` is called
- **THEN** the packet's guidance names `entity.update` as the application path
- **AND** the kernel file is unchanged by the call

### Requirement: suggest_profile degrades cleanly when no kernel exists

When the profile kernel is absent (or a stub), `meta.suggest_profile` SHALL NOT error. It SHALL return a well-formed packet indicating there is no kernel, still populating the available signals, with guidance to offer creating a kernel via `entity.create`.

#### Scenario: a vault with no kernel yields a usable packet

- **GIVEN** a vault with no `Profile/me.md`
- **WHEN** `meta.suggest_profile` is called
- **THEN** it returns a packet marking the kernel absent
- **AND** the guidance offers to create a kernel
- **AND** the call does not raise
