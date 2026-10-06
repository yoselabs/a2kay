## ADDED Requirements

### Requirement: boot catch-up refreshes every derived model

At boot, before serving, the owner SHALL bring its derived models up to the vault with a full
reconcile through every derived model (the graph and, once built, search), so a file created,
edited or deleted while no server ran is reflected in search as well as in the graph. A search
index that has never been built SHALL be left to its first build. A graph that cannot be read
SHALL be set aside and fully re-indexed, as before.

#### Scenario: a file edited while no server ran is found by its new text

- **GIVEN** a vault whose search index holds a note's original wording
- **AND** the note's file is edited on disk while no server runs
- **WHEN** the owner boots
- **THEN** a lexical search finds the new wording and no longer finds the original

#### Scenario: a file deleted while no server ran leaves search

- **GIVEN** a vault whose search index holds a note
- **AND** the note's file is deleted while no server runs
- **WHEN** the owner boots
- **THEN** the note is in neither search nor the graph
