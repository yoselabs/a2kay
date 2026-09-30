## 1. A vault is made by init only

- [x] 1.1 Failing tests (`tests/test_init_only.py`): a verb, `serve` and `migrate` in a plain folder exit non-zero naming `a2kay init` and leave the folder byte-identical; `a2kay init` makes a vault and a second run changes nothing; a clone with a committed `pack.yml` opens without init; opening a vault whose managed region was hand-edited changes no file — verify red
- [x] 1.2 `core/layout.py` `is_vault`; `core/typed_errors.py` `NotAVaultError` (kind `input`); `app.init_vault` holds the scaffolding, `build_components` refuses outside a vault and writes nothing into it — verify the refusal tests
- [x] 1.3 `a2kay init [--pack]` in `__main__.py`, printing what it created and a line when the folder is not a git repository — verify the init tests
- [x] 1.4 Test helper that initializes before building components; switch every test that builds on a fresh folder; `tests/test_init_pack_selection.py` goes through `init_vault` — verify the suite
- [x] 1.5 Update `tests/test_error_taxonomy` / preservation-surface kinds for the new errors — verify

## 2. Read verbs never write

- [x] 2.1 Failing tests (`tests/test_read_only_verbs.py`): every read and list verb on a populated vault leaves the tree and HEAD unchanged; a read verb whose body enters the write scope fails with a `bug` error and writes nothing; a write verb calling a read verb still writes — verify red
- [x] 2.2 Move the verb-marker attribute to `core`; `Call.read_only` set by `@audited` from the marker; the write scope raises `ReadVerbWroteError` for a read-only call — verify 2.1 green, and fix any read verb the sweep catches writing

## 3. Docs and close

- [x] 3.1 `docs/deploy.md` and README: `a2kay init` before the first serve; Docker volume needs init once (or a clone); `docs/glossary.md` "vault" names `pack.yml` — verify `codespell`
- [x] 3.2 `openspec validate init-only-vaults --strict` and `make check` green
