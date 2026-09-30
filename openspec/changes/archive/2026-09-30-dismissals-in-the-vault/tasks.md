## 1. Tests first
- [x] 1.1 Dismissal writes `rejected_evidence` on the statement item; `evidence` unchanged
- [x] 1.2 A rejected pair is not proposed and not pending; survives a deleted graph DB; survives a `content` edit
- [x] 1.3 A second dismissal writes nothing; an unknown statement or evidence is `not_found`
- [x] 1.4 Schema v16 drops `status` from an existing `evidence_proposal` table

## 2. Build
- [x] 2.1 `statement.yml` gains `rejected_evidence`
- [x] 2.2 `services/evidence_dismissal.py`: find the statement item, append the link, save through the store, reindex the file
- [x] 2.3 `EvidenceProposalStore`: `propose` and the queue skip rejected pairs; `dismiss`, `status` and `DISMISSED` removed
- [x] 2.4 `admin.dismiss_evidence_proposal` writes through the store
- [x] 2.5 Graph schema v16

## 3. Done
- [x] 3.1 Docs: `evidence_proposal` DDL comment, module docstrings, substrate audit note
- [x] 3.2 `openspec validate dismissals-in-the-vault --strict`; `make check`
