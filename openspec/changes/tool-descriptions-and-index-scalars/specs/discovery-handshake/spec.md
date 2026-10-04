## ADDED Requirements

### Requirement: A fixed-path kind's location is its file

The location `intro` shows for a kind SHALL be the fixed head of its file pattern, ending in `/`
when the pattern has a placeholder. A pattern with no placeholder names one file and SHALL be
shown whole, with no trailing `/`.

#### Scenario: A singleton kind points at its file

- **GIVEN** a kind whose file pattern is `Profile/me.md`
- **WHEN** `intro` lists it
- **THEN** its location is `Profile/me.md`, not `Profile/me.md/`

#### Scenario: A patterned kind points at its folder

- **GIVEN** a kind whose file pattern is `Projects/{id}-{slug}/README.md`
- **WHEN** `intro` lists it
- **THEN** its location is `Projects/`
