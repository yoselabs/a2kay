## 1. Tests first
- [ ] 1.1 Keyed merge: replace, append, keep siblings, `$delete`
- [ ] 1.2 `version` required; a stale one is refused with the current entity
## 2. Build
- [ ] 2.1 Merge in the store's save path, using the inline kind's key
- [ ] 2.2 `version` required on update (CLI, jobs, tests updated); `evidence_dismissal` → keyed update
## 3. Done
- [ ] 3.1 `openspec validate update-merges-items --strict`; `make check`
