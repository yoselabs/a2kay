## 1. One owner per config path
- [x] 1.1 `VaultLayout.validation_baseline`; app, precommit and admin use it
- [x] 1.2 `OntologyStore.template_path` / `for_layout`; compose and the template check use it
- [x] 1.3 Ontology router takes `constitution_path`
- [x] 1.4 Watcher classifies relative paths (`vault_paths.is_indexable`); export skips `layout.dot_a2kay`
- [x] 1.5 Delete `ontology_dir_for`, `for_instance`, `BASELINE_RELPATH`; fix the store docstring

## 2. One copy of the ontology
- [x] 2.1 Tests: validation sees a kind registered, changed or deleted after construction
- [x] 2.2 `ValidationService` reads the store; `register`/`deregister` removed
- [x] 2.3 `OntologyStore.load` swaps in whole

## 3. Hand edits apply
- [x] 3.1 Test: a field added to a `.yml` by hand is live under the watcher
- [x] 3.2 Watcher reloads the ontology and re-indexes on a kind-definition change

## 4. Done
- [x] 4.1 `openspec validate one-home-for-vault-config --strict`; `make check`
