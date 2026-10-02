## 1. Writer: parent by source path, one PDF

- [x] 1.1 Tests: parents created first; unknown `parent_source` fails validation; PDF attached with its hash on create, not resent on update; non-PDF and missing file fail validation.
- [x] 1.2 `Entry.parent_source`, `Entry.attachment`; validation; writer ordering and `file_path` on create.

## 2. Link sources

- [x] 2.1 Tests: one match stamped; ambiguous and unmatched reported, not written; `/` replaced; other `extra` keys kept; dry run writes nothing; apply is one commit.
- [x] 2.2 `services/migration/link_sources.py` + `a2kay-migrate link-sources`.

## 3. Delta report

- [x] 3.1 Tests: each of the six states; excluded files never opened; built-in skips.
- [x] 3.2 `services/migration/delta.py` + `a2kay-migrate delta`.

## 4. Prep

- [ ] 4.1 Tests: research folder → research + artifacts with `parent_source`; inbox → capture; undeclared frontmatter under `extra.k_frontmatter`; PDF → artifact with `attachment`; unmapped files reported; vault untouched.
- [ ] 4.2 `services/migration/prep.py` + `a2kay-migrate prep`.

## 5. Run on the real vault (new researches first, then Inbox and Calls)

- [ ] 5.1 `link-sources` dry run → report reviewed → `--apply`; doctor clean.
- [ ] 5.2 `delta` report; counts match the 2026-10-02 measurement within the D1 gap.
- [ ] 5.3 Prep new researches; AI pass edits the entries (claims.yaml → claims, kinds per ADR 0043); validate; writer dry run; write; doctor clean.
- [ ] 5.4 Same for Inbox, then Calls.
