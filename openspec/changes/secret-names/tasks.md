## 1. Tests first

- [x] 1.1 `tests/services/test_history.py`: path-shape and refuse tables — `token.png`,
  `secret-plan.md`, `id_rsa.pub`, `API_TOKEN.txt`, `credentials.md` commit; `.env`, `id_rsa`,
  `*.pem`, `.npmrc`, `.netrc`, `.git-credentials` refused, note or attachment alike
- [x] 1.2 `tests/services/test_attachment_rules.py`: both stores refuse `.env`, `id_rsa`,
  `server.pem`, `credentials.json` with `secret_file_name` and `details.pattern`, ahead of the
  media-type check; names that only mention a secret attach; a slug entity named `.env` is not
  created
- [x] 1.3 `tests/usecases/attachments/attach_a_file.feature` (`@bug:a2kay-npdx`):
  `meeting-token-notes.txt` attaches and commits; `.env` on `update` and `id_rsa` on `create`
  are refused with `secret_file_name` and nothing is written
- [x] 1.4 Error catalogue tests: `secret_file_name` in the consumer set and the frozen table

## 2. Implementation

- [x] 2.1 `core/secret_names.py`: the list, `secret_pattern`, `refuse_secret_name`
- [x] 2.2 `SecretFileNameError` (`secret_file_name`, `input`) in `core/typed_errors.py`
- [x] 2.3 `history.refused` delegates to the list; the note exemption is removed
- [x] 2.4 Attachment rules refuse a secret name after sanitizing; the router maps
  `details.argument` to `attach.name`
- [x] 2.5 The vault store refuses a secret entity file name at create

## 3. Docs

- [x] 3.1 ADR 0040 clause 5 amended; `docs/deploy.md`, glossary, `tests/usecases/README.md`

## 4. Verify

- [x] 4.1 `openspec validate secret-names --strict`
- [x] 4.2 `make test-usecases`, `make check-fast`, the touched unit files
