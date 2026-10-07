## ADDED Requirements

### Requirement: A call keeps its calendar event

The kernel `call` kind SHALL declare `event_title` and `organiser` (strings, as the invite named
them). The event's attendees SHALL go into `participants` (`list[string]`, plain names, never links);
`people` keeps the matched persons.

#### Scenario: A call from an invite
- **WHEN** a call is created with `event_title`, `organiser` and two `participants`
- **THEN** a read returns them as written

### Requirement: A decision says who decided

The kernel `decision` kind SHALL declare `decided_by`, enum `owner | session`: `session` marks a
choice a session made alone, not yet ratified by the owner. A decision row's summary SHALL show it.

#### Scenario: Unratified decisions are one query
- **WHEN** `find(type="decision", where={"decided_by": "session"})` is called
- **THEN** only the decisions a session made are returned
