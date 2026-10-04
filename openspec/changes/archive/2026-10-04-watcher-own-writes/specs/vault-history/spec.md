## MODIFIED Requirements

### Requirement: The watcher commits out-of-band edits as one batch

When the on-serve watcher handles a debounced burst, history SHALL commit, as one commit
labelled "external edit" with principal `fs`, every changed indexable path and every changed
path under `.a2kay/` (subject to the refuse-list). The watcher skips reconciling a2kay's own
writes (surface-reconciler) but SHALL still run the batch for every burst, including one made
only of a2kay's own writes: a verb commits before the batch runs, so its paths are already
clean, and a server write still dirty when the batch runs SHALL be committed in the batch.

#### Scenario: An edit made in an editor is committed

- **GIVEN** a served vault with a clean working tree
- **WHEN** a human edits person "Sam Okoro" in an editor
- **THEN** after the debounce one commit labelled "external edit" holds the change with
  `A2kay-Principal: fs` and `A2kay-Entity: kay://entity/person/sam-okoro`

#### Scenario: A verb write is not recommitted by the watcher

- **WHEN** a verb writes and commits, and the watcher's burst for that write fires
- **THEN** no additional commit is created
