## 1. Tests first
- [x] 1.1 A hand-broken write rule and an unparseable file are reported; nothing is written
- [x] 1.2 `a2kay doctor` exits 1 on a finding, 0 on a clean vault

## 2. Build
- [x] 2.1 `graph.doctor` (CLI): validate_vault plus per-file `validate_entity` and parse findings
- [x] 2.2 `a2kay doctor` shortcut; exit code
- [x] 2.3 Docs: deploy/operator notes, glossary

## 3. Done
- [x] 3.1 `openspec validate vault-doctor --strict`; `make check`
