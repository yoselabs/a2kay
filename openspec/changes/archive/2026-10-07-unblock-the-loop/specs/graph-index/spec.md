## ADDED Requirements

### Requirement: Catch-up parses only the files whose size or modified time moved

The graph SHALL record, for every file it indexes, the file's size and modified time as they
were just before the file was read. A catch-up scan (at start, after a sync merge, on a
watcher burst) SHALL open a file only when it has no node, has no recorded stamp, or its
current size or modified time differs from the stamp. A file it opens whose content is
unchanged SHALL get its new stamp recorded and SHALL NOT be reported as modified. Removing a
file's node SHALL drop its stamp. The stamps SHALL be added to an existing graph without
emptying it: a graph without them is caught up by parsing every file once.

An edit that keeps a file's size and restores its old modified time is not detected by the
scan; it is picked up when the file next changes.

#### Scenario: An unchanged vault is not parsed

- **GIVEN** an indexed vault of five notes, none changed since
- **WHEN** the catch-up scan runs
- **THEN** it reports no divergence and parses no file

#### Scenario: An edit is parsed and reported

- **GIVEN** an indexed vault whose note `n2` was then edited
- **WHEN** the catch-up scan runs
- **THEN** it parses only `Notes/n2.md` and reports it modified

#### Scenario: A rewrite with the same bytes costs one parse

- **GIVEN** an indexed vault whose note `n1` got a new modified time and the same content
- **WHEN** the catch-up reconcile runs, and then the scan runs again
- **THEN** the first run parses only `Notes/n1.md` and reports nothing modified
- **AND** the second run parses no file

#### Scenario: A watcher burst uses the same stamps

- **GIVEN** an indexed vault whose note `n4` was edited and whose note `n0` was not
- **WHEN** the scan runs over the paths `Notes/n0.md` and `Notes/n4.md`
- **THEN** it parses only `Notes/n4.md` and reports it modified

#### Scenario: A graph from before the stamps keeps its nodes

- **GIVEN** an indexed graph file that has no stamps
- **WHEN** a2kay opens it and catches up
- **THEN** every node is still there, every file is parsed once
- **AND** the next scan parses no file

#### Scenario: A deleted file is still reported

- **GIVEN** an indexed vault whose note `n0` was deleted
- **WHEN** the catch-up scan runs
- **THEN** it reports `Notes/n0.md` deleted without parsing any file
