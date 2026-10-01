## 1. Kind format

- [ ] 1.1 Tests: `guidance` round-trips and `describe` returns it; a `template` key is a `template:replaced` finding and is ignored; companions are emitted by composition
- [ ] 1.2 `EntityType`: drop `template`, add `guidance`; meta-schema: `template` in `REPLACED_KEYS`, `guidance` allowed; `ontology.describe`/`list` and `wire/models.py` drop `template`/`has_template` and carry `guidance`

## 2. No template code

- [ ] 2.1 Tests: a create writes only the caller's fields plus server-owned keys and the caller's body; a project's timeline is created with an empty body
- [ ] 2.2 Delete `services/files/compose.py` rendering, `OntologyStore.template_path`/`_check_template_exists`, `VaultLayout.templates_dir`, the installer's template copying, the memory store's `templates`; `companion_types` by composition alone
- [ ] 2.3 `TemplateMissingError` deleted if nothing raises it

## 3. Packs

- [ ] 3.1 Delete `bootstrap/core/templates/` and every pack `templates/`; drop `template:` from every kind
- [ ] 3.2 Move each template's advice into the kind's `guidance` and each `status` into a `default`; `timeline` body `optional`

## 4. Tests and docs

- [ ] 4.1 Tests that relied on template bodies or `{{ }}` rendering are rewritten or deleted
- [ ] 4.2 Glossary and the vault-layout/ADR text that names templates; `openspec validate --strict`; `make check`

## 5. Kay-vault

- [ ] 5.1 Delete `.a2kay/templates/`, refresh kind copies; doctor exits 0
