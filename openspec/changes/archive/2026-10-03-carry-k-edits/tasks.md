## 1. Carry

- [x] 1.1 Tests: a non-overlapping K edit merges and keeps the vault's own lines; an overlapping one is a conflict and writes nothing; a K-added link is translated; a second run carries nothing; frontmatter change reported; fan-out and unnamed files listed.
- [x] 1.2 `services/migration/carry.py`; `a2kay-migrate carry-edits`.

## 2. Run

- [x] 2.1 Dry run over K; read the conflicts; trial apply in a clone; fresh-index doctor 0.
- [x] 2.2 Apply to the vault; doctor; commit.
