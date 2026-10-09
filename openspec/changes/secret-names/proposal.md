## Why

History's refuse-list matched words, not files: `*token*`, `*secret*` and `credentials*`. The
a2kay-oub fix spared notes, but an attachment named `token.png` or `secret-plan.pdf` was still
written, reported as a success, and silently never committed or synced (a2kay-npdx, found by the
use-case layer). A file the owner believes is kept is not, and nothing tells the agent.

## What Changes

- One list of secret file names for every file, notes and attachments alike, naming files that
  hold a credential by what they are (`.env`, `.env.*`, `.envrc`, `*.pem`, `*.key`,
  `credentials`, `credentials.json`, `client_secret*.json`, `.npmrc`, `.pypirc`, `.netrc`,
  `.git-credentials`, the SSH private keys by name). `*token*`, `*secret*` and `credentials*`
  are dropped; the note-only exemption goes with them.
- **New error code** `secret_file_name` (kind `input`): a verb refuses an attachment name or an
  entity file name on the list before anything is written; `details` name the file, the pattern
  and the argument; the message tells the caller to rename.
- History's refuse-list is the same predicate and stays as the backstop for files put in the
  vault by hand. No verb write reaches it.

## Capabilities

### Modified Capabilities

- `vault-history`: the refuse-list is narrowed to secret files, each entry justified, and
  verbs refuse those names at write time.
- `entity-attachments`: the guarded attach refuses a secret file's name with `secret_file_name`.
- `self-correcting-errors`: the consumer catalogue gains `secret_file_name`.

## Impact

- `src/a2kay/core/secret_names.py` (new: the list and the predicate), `core/typed_errors.py`,
  `services/history.py`, `services/files/attachments.py`, `services/files/store.py`,
  `routers/entity.py`.
- Files named `token.png`, `API_TOKEN.txt` or `credentials.md` now commit and sync. A file
  already left out under the old list is picked up by the next workspace sweep.
- ADR 0040 clause 5 amended; `docs/deploy.md` and the glossary updated.
