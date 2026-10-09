## Context

The refuse-list lived in `services/history.py` and only ran when history staged a path, after
the write had succeeded. The use-case layer's history invariant (nothing refused, nothing held
back) turned that silent drop into a failing scenario (a2kay-npdx).

## Decisions

### D1. Name secret files, not secret words

A pattern is kept only when the file name alone says the file holds a credential. `*token*`,
`*secret*` and `credentials*` matched knowledge (`token-costs.md`, `secret-plan.pdf`,
`credentials-review.md`) as often as credentials, so they go, and with them the note-only
exemption a2kay-oub added. One list for every file means one answer to "is this kept?".

SSH keys are listed by the exact names `ssh-keygen` writes, not `id_rsa*`: a glob would also
refuse the public `.pub` half and a note named `id_rsa-explained.md`. A key renamed by hand is not
caught; that is the price of a list that never refuses knowledge.

`*.key` stays although Keynote uses the extension: Keynote is not an allowed attachment media
type, and a TLS private key under that name is the common case.

### D2. Refuse at write time, keep the staging check as a backstop

A verb checks the name before anything is written and raises `secret_file_name` (kind `input`:
the caller fixes it by renaming). For attachments the check is in the shared attachment rules
(`prepare`), right after the name is sanitized and before the media-type check — `.env` and
`id_rsa` have no extension, and would otherwise be refused as an unknown media type, which says
nothing about the real reason. Both entity stores call `prepare`, so both refuse alike. The vault
store also checks an entity's own file name at create; with the kernel layouts only a slug-named
kind with an id like `.env` can reach it, so it is a backstop too, and the in-memory store, which
has no file names, has nothing to check.

History keeps refusing the same names when it stages, for files put in the folder by hand. It
never fires for a verb's write, which the use-case invariant asserts on every scenario.

### D3. The list lives in `core`

Both the attachment rules and history need the predicate; history importing the attachment
rules, or the reverse, is the wrong direction. `core/secret_names.py` holds the list and the
predicate; `history.refused` delegates to it and keeps its name for its callers.

## Risks

- Files the old list refused are now committed and pushed. A real credential named only by a
  word (`API_TOKEN.txt`) is no longer caught by name. Accepted: the owner decided names that
  merely mention a secret are knowledge; the narrow list covers the conventional files.
