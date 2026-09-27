## ADDED Requirements

### Requirement: A hand-edited kind applies without restart

While `serve` runs, a change to a kind definition file in the vault's ontology directory
SHALL reload the ontology and re-index the vault. A reader SHALL see either the ontology
before the reload or after it, never a partly loaded one.

#### Scenario: A field added by hand is live

- **GIVEN** `serve` running over a vault with kind `note`
- **WHEN** a field `mood` is added to `note.yml` by hand
- **THEN** within the watcher's debounce `note` has a `mood` field for every reader
