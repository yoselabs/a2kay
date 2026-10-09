## ADDED Requirements

### Requirement: Secret files never enter the vault or its history

There SHALL be one list of secret file names, applied alike to notes, attachments and every
other file, matched case-insensitively against the file name in any folder: the refuse-list.
It SHALL name files
that hold a credential because of what they are, and SHALL NOT hold a pattern that matches a word
inside an ordinary name. The list, and why each entry is on it:

- `.env` and `.env.*` — dotenv files: by convention an application's secrets, one file per
  environment (`.env.local`, `.env.production`).
- `.envrc` — direnv's file, which exports variables, credentials among them, into the shell.
- `*.pem` and `*.key` — private keys and certificates with their keys, in PEM or raw form.
- `credentials` and `credentials.json` — the AWS shared credentials file (no extension) and the
  usual name of a downloaded service-account or API credentials file.
- `client_secret*.json` — the OAuth client secret file Google's console downloads.
- `.npmrc`, `.pypirc`, `.netrc` and `.git-credentials` — package-registry and host logins, kept
  in plain text under these fixed names.
- `id_rsa`, `id_dsa`, `id_ecdsa`, `id_ecdsa_sk`, `id_ed25519` and `id_ed25519_sk` — the SSH
  private keys `ssh-keygen` writes. Their `.pub` halves are public and are not on the list.

Every verb SHALL refuse a write that would create a file whose name is on the list — an
attachment's name, or an entity's own file name — with `secret_file_name`, before anything is
written. `details` SHALL carry `name`, the `pattern` it matched and the `argument` that produced
it, and the message SHALL tell the caller to rename the file.

Every staging path — verb commit, watcher batch, boot recovery and workspace sweep — SHALL
refuse a path on the list, as a backstop for files put in the vault by hand. A refused path
SHALL NOT be staged, the rest of the commit SHALL proceed, and a `refused` operator alert naming
the path SHALL be raised. Because verbs refuse first, no path a verb writes SHALL reach this
backstop.

#### Scenario: A credentials file is never committed

- **GIVEN** an untracked `.env` and a changed note in the vault
- **WHEN** the workspace sweep runs
- **THEN** the note is committed and `.env` is not
- **AND** the history status shows a `refused` alert naming `.env`

#### Scenario: A verb refuses a secret file name before writing

- **WHEN** `update` attaches a file named `id_rsa` to an entity
- **THEN** it fails with `secret_file_name` and nothing is written
- **AND** history refuses nothing

#### Scenario: A note about tokens is committed

- **GIVEN** a new note `Researches/7-x/artifacts/token-costs.md`
- **WHEN** it is written through a verb
- **THEN** it is committed

#### Scenario: An attachment that only mentions a secret is committed

- **GIVEN** attachments `a.attachments/token.png` and `a.attachments/secret-plan.pdf`
- **WHEN** they are written through a verb
- **THEN** each is committed

#### Scenario: A public key is committed and a private key is not

- **GIVEN** `id_rsa.pub` and `id_rsa` placed in the vault by hand
- **WHEN** the workspace sweep runs
- **THEN** `id_rsa.pub` is committed and `id_rsa` is refused

## REMOVED Requirements

### Requirement: Staging never adds a refused path

**Reason**: Its list refused words (`*token*`, `*secret*`, `credentials*`), so an attachment
named `token.png` was written, reported as a success and silently never committed (a2kay-npdx);
and it refused only at staging, after the write.

**Migration**: Replaced by "Secret files never enter the vault or its history": one narrowed
list for every file, refused by the verb before writing (`secret_file_name`), with staging's
refusal kept as the backstop for files placed by hand. Its scenarios carry over: the `.env`
sweep scenario unchanged, the note about tokens unchanged; "A verb cannot commit a refused path"
becomes "A verb refuses a secret file name before writing"; "A token file that is not a note is
still refused" is reversed by owner decision (2026-10-09) into "An attachment that only mentions
a secret is committed".
