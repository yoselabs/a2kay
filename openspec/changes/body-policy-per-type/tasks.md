## 1. Declare it

- [x] 1.1 `BodyPolicy = Literal["optional", "expected", "none", "derived"]` in `core/schema.py`
- [x] 1.2 `EntityType.body: BodyPolicy = "optional"`, declared beside `projection`
- [x] 1.3 `EntityType.body_policy` property resolving `derived` from `projection`
- [x] 1.4 Schema-load error when `body` is declared alongside `projection`

## 2. Check it

- [x] 2.1 `body_policy` added to `CheckName` and `DEFAULT_SEVERITY` (warn)
- [x] 2.2 `validate_entity` emits it: `none` + non-empty body, `expected` + empty body
- [x] 2.3 `derived` asserts nothing — the converter owns that body

## 3. Declare the kernel types

- [x] 3.1 `expected` for the content types (scoping_doc, artifact, journal, register_item, decision, signal, register, project, research, timeline)
- [x] 3.2 `optional` left implicit for the one-line types (person, company, source, purchase_list)

## 4. Prove it

- [x] 4.1 Test: `none` + a body warns; `none` + no body is clean
- [x] 4.2 Test: `expected` + empty body warns; whitespace-only counts as empty
- [x] 4.3 Test: `optional` asserts nothing either way
- [x] 4.4 Test: a projected type resolves to `derived` and asserts nothing
- [x] 4.5 Test: declaring `body` with `projection` is a schema error
- [x] 4.6 Test: `validation_overrides` can escalate `body_policy` to block
- [x] 4.7 Test: every existing ontology yml still loads (default is `optional`)
- [x] 4.8 `make check` green, no carve-outs
