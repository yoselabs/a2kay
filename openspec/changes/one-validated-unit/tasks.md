## 1. The unit

- [x] 1.1 `Entity(type, frontmatter, body, uri=None)` replaces `EntityRef`
- [x] 1.2 `Entity.from_document(type, doc)` for the file path
- [x] 1.3 `Document` keeps no type — parsing cannot answer that question

## 2. The consumers

- [x] 2.1 `validate_entity(entity)`
- [x] 2.2 `validate_refs(entity)`, refusing an entity with no uri
- [x] 2.3 `validate_vault(entities)` — one iterable, both passes
- [x] 2.4 `resolve_pending(key, target_uri)` — the `type=""` is gone

## 3. Prove it

- [x] 3.1 Test: an entity from a payload has no uri and validates
- [x] 3.2 Test: a Document becomes an Entity by naming its type
- [x] 3.3 Test: both checks take the same unit
- [x] 3.4 Test: `validate_refs` refuses an unwritten entity
- [x] 3.5 Test: `EntityRef` is gone
- [x] 3.6 `make check` green, no carve-outs
