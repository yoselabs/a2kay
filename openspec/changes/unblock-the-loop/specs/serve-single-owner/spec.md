## ADDED Requirements

### Requirement: The server accepts connections before boot indexing finishes

`serve` SHALL accept connections as soon as its stores are open and its boot recovery commit is
made, whatever the size of the vault. Bringing the graph up to date with files edited while the
server was down (boot catch-up) SHALL run as a background task after the server accepts
connections, never before. Boot catch-up SHALL apply its changes in short batches, each under
the write guard, yielding between batches, and SHALL publish no `ChangeEvent`s.

While boot catch-up runs:

- a read SHALL be answered at once from the persisted graph, with no wait, no error and no
  marker in the response; it may lag only for files edited while the server was down, or, on
  a first-ever boot, for files not yet indexed;
- a write SHALL wait for at most the batch in progress, then run as usual;
- a catch-up batch SHALL judge each path as it is on disk when the batch runs, so a write that
  landed after the catch-up started is neither undone nor pruned.

If the graph's indexes are found corrupt during boot catch-up, the server SHALL set the graph
file aside, start a fresh one in place without restarting, and finish catch-up as a full index.
One-shot CLI commands that are not `serve` SHALL keep indexing before they run.

#### Scenario: The port accepts connections while catch-up runs

- **GIVEN** a fixture vault of 2,000 notes, a persisted graph, and a boot catch-up held open by a slow fake indexer
- **WHEN** `serve --transport http` starts
- **THEN** its port accepts a connection within 3 seconds of process start
- **AND** an MCP `initialize` succeeds while the catch-up is still running

#### Scenario: A read during catch-up is answered from the persisted graph

- **GIVEN** a persisted graph holding person "Robin Vale" and a boot catch-up still running
- **WHEN** `entity.read` asks for `person/robin-vale`
- **THEN** it returns the entity without waiting for the catch-up to finish

#### Scenario: An edit made while the server was down converges

- **GIVEN** company "Fabrikam" was edited on disk while the server was stopped
- **WHEN** `serve` starts and its boot catch-up finishes
- **THEN** the graph holds Fabrikam's edited content
- **AND** no `ChangeEvent` was published for it

#### Scenario: A write during catch-up waits only for one batch

- **GIVEN** a boot catch-up applying a batch held open by a slow fake indexer
- **WHEN** `entity.create` writes note "Zephyr launch"
- **THEN** the create completes as soon as that batch ends, before the catch-up finishes

#### Scenario: A create during catch-up is not pruned

- **GIVEN** a boot catch-up whose scan found no file at `Notes/zephyr-launch.md` and a stale node for it
- **WHEN** `entity.create` writes note "Zephyr launch" at that path before the catch-up applies its removals
- **THEN** after the catch-up finishes `note/zephyr-launch` is in the graph with the created content

#### Scenario: A corrupt graph is replaced without a restart

- **GIVEN** a graph file whose indexes raise the known drift error during boot catch-up
- **WHEN** `serve` starts
- **THEN** the graph file is set aside, a fresh graph is indexed from the vault, and the process keeps serving
- **AND** reads made after the catch-up finishes see every entity of the vault

#### Scenario: A one-shot CLI command still indexes first

- **GIVEN** a note "Fabrikam kickoff" edited on disk with no server running
- **WHEN** a one-shot CLI query runs
- **THEN** its result reflects the edited note
