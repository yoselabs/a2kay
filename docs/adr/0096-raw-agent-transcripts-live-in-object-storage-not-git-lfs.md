---
id: 0096
title: Raw agent transcripts live in object storage, not in git or LFS
statement: The raw archive of agent sessions is kept as hash-named objects in an S3-compatible bucket, outside the vault and outside git LFS; the vault holds only the readable conversation and a record with a locator. An exception to ADR 0041's rule that attachments are committed.
concerns: [attachments, jobs]
status: accepted
decided_by: owner
updated: 2026-12-03
---

# 0096 — Raw agent transcripts live in object storage, not in git or LFS

## Context

ADR 0041 commits every attachment, binaries through git LFS, and rejected an off-git blob store. Agent transcripts are a different
size and shape: 14.2 GB raw (3.4 GB with zstd) on one machine, 70% of them from unattended harness runs, most of it envelope,
images and hook output. Measured 2026-12-03: GitHub is past its recommended repository size for this, zstd archives do not
delta, a push is capped at 2 GB, and a secret in a transcript would stay in history. The owner does not want LFS extended.

## Decision

1. **The raw archive is one immutable `tar.zst` per session snapshot**, named by its sha256, in an S3-compatible bucket
   (Backblaze B2 is one endpoint). A session that grows is a new object; the old one stays.
2. **The vault holds the readable layer only**: a `conversation` for a session the owner started, with a `record`
   (`stored: false`, `locator`, `sha256`; ADR 0095). Sessions an unattended harness started are archived and have no entity.
3. **ADR 0041 stands for every other attachment.** This is an exception for the raw agent archive, not a second rule for attachments.
4. **No client-side encryption**: a lost key would lose the copy this exists to keep. The bucket is private with server-side encryption.

## Rejected

- **A GitHub repository or git LFS for the raw files**: size, push cap, history that cannot forget a secret, and the LFS trouble the owner rejected.
- **The vault's own attachment store**: it would put gigabytes of machine output into the owner's knowledge history.

## Consequences

- Reading a raw transcript needs the bucket and its credentials; the readable conversation does not.
- The archive job never deletes or edits a source file, and verifies a sample of uploaded objects weekly.

## History

- 2026-12-03: accepted by the owner (grill for epic a2kay-7mxq).
