## MODIFIED Requirements

### Requirement: Staging never adds a refused path

Every staging path — verb commit, watcher batch, boot recovery and workspace sweep — SHALL
refuse any path matching `.env*`, `.envrc`, `*secret*`, `*token*`, `credentials*`, `*.pem`,
`*.key` or `id_rsa*`. A refused path SHALL NOT be staged, the rest of the commit SHALL
proceed, and a `refused` operator alert naming the path SHALL be raised.

#### Scenario: A credentials file is never committed

- **GIVEN** an untracked `.env` and a changed note in the vault
- **WHEN** the workspace sweep runs
- **THEN** the note is committed and `.env` is not
- **AND** the history status shows a `refused` alert naming `.env`

#### Scenario: A verb cannot commit a refused path

- **WHEN** a writer inside a scope touches `notes/api-token.md`
- **THEN** that path is left unstaged and a `refused` alert is raised

#### Scenario: A note about tokens is committed

- **GIVEN** a new note `Researches/7-x/artifacts/token-costs.md`
- **WHEN** it is written through a verb
- **THEN** it is committed

#### Scenario: A token file that is not a note is still refused

- **GIVEN** `Agents/API_TOKEN.txt`, `.env.md` and an attachment `a.attachments/token-x.pdf`
- **THEN** each is refused
