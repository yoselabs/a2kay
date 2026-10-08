## 1. Grammar
- [x] 1.1 `set[...]` in `field_types.parse`, `FieldSpec.is_set`, intro shows the token
## 2. Merge
- [x] 2.1 One patch function: fields (null removes, objects merge, rest replace), remove, add
- [x] 2.2 Both stores take `fields`/`add`/`remove`; `unset`, `$delete`, `replacing`, the extra special case gone
## 3. Update verb
- [x] 3.1 `add`/`remove` parameters, resolution of `add`, refusals, `members` in the result
- [x] 3.2 Callers of `unset` moved to `null` (adopt-inbox, delete's link removal)
## 4. Ontology
- [x] 4.1 Packs: link lists, aliases, tags, participants, employment become sets
- [x] 4.2 Live vault ontology through `a2kay ontology update`; `validate_vault` before and after
## 5. Done
- [x] 5.1 `make check` green; live check on a test vault
