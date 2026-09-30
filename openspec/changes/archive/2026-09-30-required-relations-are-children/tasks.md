## 1. Tests first
- [x] 1.1 A project with its timeline file passes; one without it is reported, naming the relation and kind
- [x] 1.2 `validate_entity` reports no typed required relation; a wildcard one is still a frontmatter check

## 2. Build
- [x] 2.1 `missing_children` over the index; `validate_vault` reports it
- [x] 2.2 `_check_required_relations` checks wildcard relations only; old tests moved

## 3. Done
- [x] 3.1 `openspec validate required-relations-are-children --strict`; `make check`
