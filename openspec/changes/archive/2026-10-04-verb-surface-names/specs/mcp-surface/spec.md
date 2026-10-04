## ADDED Requirements

### Requirement: A verb's surfaces are checked when it is declared

The verb decorators (`read`, `write`, `list_`) SHALL accept only the surface names `mcp`, `api`
and `cli`. Any other name, or an empty surface list, SHALL raise `ValueError` when the decorator
is applied, naming the rejected value and the allowed set — never mount the verb on fewer surfaces
than it lists. Surface names SHALL be typed as a `Literal`, so a type checker flags an unknown name
at the call site.

#### Scenario: A typo is refused at declaration

- **GIVEN** a verb declared with `surfaces=("mpc",)`
- **WHEN** the decorator is applied
- **THEN** it raises `ValueError` naming `mpc` and the allowed `mcp`, `api`, `cli`

#### Scenario: An empty surface list is refused

- **GIVEN** a verb declared with `surfaces=()`
- **WHEN** the decorator is applied
- **THEN** it raises `ValueError`

#### Scenario: Known names still mount in canonical order

- **GIVEN** a verb declared with `surfaces=("cli", "api")`
- **WHEN** the decorator is applied
- **THEN** the verb mounts on `api` and `cli`, in that order
