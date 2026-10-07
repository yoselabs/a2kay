## ADDED Requirements

### Requirement: A name row says which alias found it

A `find(text=…)` row with `match` `name` that the text reached through one of the entity's aliases,
exactly or as a prefix, SHALL carry `alias`: that alias as the entity's file spells it. A row the
text reached through its ref, id or title SHALL NOT carry `alias`.

#### Scenario: An old code is shown as the alias it is

- **GIVEN** research `166` titled "Agent factory" with alias `P168`
- **WHEN** `find(text="p168")` is called
- **THEN** the first row is research `166` with `match` `name` and `alias` `P168`

#### Scenario: A title match names no alias

- **GIVEN** the same research
- **WHEN** `find(text="Agent factory")` or `find(text="research/166")` is called
- **THEN** its row carries no `alias`
