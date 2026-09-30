## 1. Tests first
- [ ] 1.1 origin/client/research on project, research on stage, employment on person, statements on decision validate and index as specified

## 2. Build
- [ ] 2.1 Kernel and k pack YAML; `employment` inline kind; templates where a field needs a line

## 3. Data (kay-vault, through the store, doctor before and after)
- [ ] 3.1 Drop: `of`, `opened`, `kind`, `name`, `decision.source_id`, unmatched `tags`
- [ ] 3.2 Move: `source.link` → `url`; `company.body` → body; `register_item.source_id` → `aliases`
- [ ] 3.3 Into `extra`: `k_source`, `migration_status`, `sources_note`, health/register rows; migration code reads `extra.k_source`
- [ ] 3.4 Declare: entity-naming tags → `employment` / `project.research`; `client`/`relationship` → `client`/`origin`; `research.related` → body links
- [ ] 3.5 Refresh the vault's pack copies; `a2kay doctor` exits 0

## 4. Done
- [ ] 4.1 `openspec validate vault-kind-fields --strict`; `make check`
