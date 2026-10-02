## 1. Prune on a whole-vault walk

- [x] 1.1 Tests: a deleted file's node is gone after reindex and its link is reported broken; live nodes survive.
- [x] 1.2 `index_vault` prunes file-backed nodes the whole-vault walk did not meet, before binding.
- [x] 1.3 Replay: the stale default graph (2,674 nodes) against the vault before e9c2df7 now reports 13 broken links, as a fresh index does (was 0); 1,298 nodes after.
- [ ] 1.4 Reindex the default instance; `make check` green.
