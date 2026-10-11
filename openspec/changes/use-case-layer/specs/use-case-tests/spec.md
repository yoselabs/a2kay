## ADDED Requirements

### Requirement: A use case is one feature file in its domain folder

The suite SHALL hold each actor goal as one Gherkin `.feature` file under `tests/usecases/<domain>/`.
The goal SHALL be stated as the actor would state the task. The main success scenario SHALL come
first and its extensions SHALL follow in the same file. The domain SHALL be the one that
`tests/usecases/README.md` maps the file's first `@spec:<capability>` tag to. A new case for an
existing goal SHALL be added to that goal's file.

#### Scenario: A new case extends its goal

- **GIVEN** `entities/move_an_entity.feature` exists
- **WHEN** a bug in moving an entity is fixed
- **THEN** its regression scenario is added to `entities/move_an_entity.feature` with `@bug:<bead id>`
- **AND** no new feature or test file is created for it

#### Scenario: Every spec tag names a real capability

- **WHEN** the suite runs
- **THEN** a check fails if any `@spec:` tag names a capability with no `openspec/specs/<capability>/`
- **AND** it fails if a feature's folder is not the domain of its first `@spec` tag

### Requirement: Scenarios drive the actor's real surface

A scenario SHALL act through the surface its actor uses: the MCP tools through a client for
`@agent`, the `a2kay` CLI or daemon for `@owner`, and the job runtime for `@scheduler`. Its `Then`
steps SHALL assert only what that actor can see.

#### Scenario: An agent scenario sees the error envelope

- **WHEN** a scenario's call is refused
- **THEN** the step reads the refusal's `code` and `details` from the MCP result the client received

### Requirement: Steps come from one vocabulary

Scenarios SHALL use the phrases in `tests/usecases/STEPS.md` verbatim. A new phrase SHALL be added
there with at least two uses, and only after no existing phrase can be parameterized to say it.

#### Scenario: A step not in the vocabulary is caught

- **WHEN** a feature uses a step phrase that matches no entry in `STEPS.md`
- **THEN** the vocabulary check fails, naming the file and the step

### Requirement: Written but unimplemented scenarios are pending, not hidden

A scenario tagged `@pending` SHALL be collected and reported as skipped. A scenario without
`@pending` whose step has no implementation SHALL fail.

#### Scenario: A pending scenario is visible in the run

- **WHEN** `just check` runs with pending scenarios
- **THEN** each is reported as skipped with reason `pending: steps not implemented`

### Requirement: Every scenario runs isolated

Each scenario SHALL get its own vault, config home, `HOME`, git configuration and instance name.
It SHALL bind only port 0 and SHALL never read or write the user's real configuration, login items
or git hooks. A scenario that needs launchd or the user's home SHALL be pinned to one worker by an
`xdist_group`. A scenario that needs a real model SHALL be marked `model`.

#### Scenario: A CLI scenario cannot touch the real config

- **WHEN** an `@owner` scenario runs `a2kay init` and `a2kay token`
- **THEN** every file it writes is under the scenario's tmp directory
- **AND** `~/.config/a2kay` is unchanged
