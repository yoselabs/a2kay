## Context

See proposal.md for motivation. This design replaces the 2026-09-28 draft:
- the draft had a per-attachment `keep: all_versions | latest` split, a trash, a restic job for
  the latest-only bytes, and a per-path LFS list in `.gitattributes` rewritten on every write;
- on 2026-09-30 the owner dropped the split: everything in the vault is committed, text as git
  content, binaries through LFS;
- `server-owned-history` had already dropped the trash;
- a design review (Fable, 2026-09-30) shaped D2, D5, D6 and D7 below.

The current state that shapes the approach:

- `services/files/attachments.py` (`AttachmentStore`) writes bytes with `write_bytes` into
  `{stem}.attachments/` (leaf) or `{dir}/attachments/` (container, beside `README.md`). The
  manifest entry is `{name, media_type, size, role}`, with no hash.
- `entity_store_memory.py` keeps bytes in a dict with its own upsert and selection code. It
  skips the name, media-type and size guards and defaults the media type to
  `application/octet-stream`, so the two stores disagree on the same input.
- `core/layout.py` writes `.gitattributes` once, naming `raw/**` and `artifacts/**`, a dead
  layout. Every attachment binary is therefore committed as ordinary git content.
- `git-lfs` 3.7 is installed on the owner's Mac. `git lfs install` was never run, so no
  filter is configured: a `filter=lfs` line alone would still commit raw bytes.
- The new vault (`a2kay-vault`, not yet cut over) tracks 110 attachment files raw, 76 MB of
  `.git` (pdf, gz, tbi, png, pptx, …).
- `server-owned-history` provides:
  - exact-path commits;
  - the watcher and the daily sweep (untracked files up to 1 MiB);
  - sync: fetch, then merge, then push;
  - the conflict lock (`MERGE_HEAD`).

## Goals / Non-Goals

**Goals:**

- Binary attachment bytes never reach git as ordinary content: not from a verb, not from the
  watcher, not from the sweep.
- Text attachments stay diffable git content.
- Both entity stores apply one set of attachment rules and return the same results.
- The manifest records a hash, so missing or wrong bytes, including an unfetched LFS pointer,
  are detectable.

**Non-Goals:**

- Served retrieval of large attachments over the wire. The 1 MiB wire ceiling is unchanged.
- Rewriting history, as an automatic step. The owner's migration choice is described in the
  Migration Plan.
- Content-addressed deduplication.
- Raw call audio: it leaves the vault (bead a2kay-4v1).

## Decisions

### D1 — LFS by static path patterns

The `.gitattributes` managed block routes every file in an attachment folder through LFS and
excepts known text extensions:

```
**/*.attachments/** filter=lfs diff=lfs merge=lfs -text
**/attachments/** filter=lfs diff=lfs merge=lfs -text
**/*.attachments/**/*.[cC][sS][vV] -filter !diff !merge !text
**/attachments/**/*.[cC][sS][vV] -filter !diff !merge !text
…one pair per text extension
```

- The last matching line wins per attribute. The text lines unset the filter and leave diff,
  merge and end-of-line handling at git's defaults:
  - `!` means "unspecified";
  - `-diff -merge` would mark the file binary;
  - `text` would normalize line endings and change the bytes the manifest hashed.
- Extensions are matched case-insensitively through bracket classes. `core.ignorecase`
  differs between macOS and Linux, so `*.csv` alone would route `DATA.CSV` differently on the
  two.
- The patterns never change on a write. Why: a per-path list (the draft) rewrote the block on
  every binary write, and two machines adding binaries both edit it. That gives a merge
  conflict, which locks the whole knowledge base.
- An unknown extension goes to LFS. That is the safe side: still versioned, just not diffable.
- `**/attachments/**` also matches an owner folder named `attachments` that is not a2kay's.
  Its files go to LFS, which is still safe. a2kay owns that folder name in the layout.

Rejected:
- the per-path list derived from manifests (churn, cross-machine conflicts);
- a size threshold (the owner rule: binaries never as git content);
- `git lfs track` from code (writes lines outside the managed block).

### D2 — Text is decided by the name, and checked against the bytes

`core/attachments.TEXT_EXTENSIONS` is the one table: `md, txt, csv, tsv, json, yaml, yml,
xml, toml, html, htm, ndjson`. It feeds both the `.gitattributes` block and the write check.
`is_text_name(name)` compares the lower-cased suffix against it.

A write whose name is text-named SHALL hold bytes with no NUL in the first 8 KiB. Otherwise it
is refused with `attachment_binary_as_text` (input).
- Why refuse: such a file would be committed raw, which breaks the owner rule.
- Why not rename: a silent rename breaks the name the note embeds.
- UTF-16 text contains NULs and is refused. Accepted: it is rare, and it can be attached under
  a non-text extension.

Rejected: deciding by media type. Git routes by path, and the name is what git sees.

### D3 — One set of attachment rules above both stores; no blob-store port

The draft put the bytes behind a `BlobStore` port (put, get, exists, trash, verify) with a
memory adapter and a folder adapter. That port is dropped:
- without the keep split, the folder adapter varies nothing;
- the rules that must be shared are domain rules, not storage:
  - name guard and NFC normalization;
  - collision check;
  - media-type allowlist;
  - size cap;
  - text check;
  - hash;
  - upsert and selection;
- a port beside the note writer would split one transaction (delete note and folder) across
  two adapters.

`services/files/attachments.py` exposes the rules as functions both stores call:
- `prepare(existing, data, name, media_type, role) -> Attachment` runs every guard and returns
  the entry with `sha256`;
- `record(existing, entry)` upserts by name;
- `pick(entries, name)` selects one entry.

The file store writes the bytes. The memory store keeps them in its dict. Both return the same
`Attachment` for the same input, and a parity test pins it.

`Attachment` gains `sha256: str | None`. Key order: `name, media_type, size, sha256, role`.
An old entry without `sha256` reads as `None`.

Identical re-attach, same name and same `sha256`: nothing is written, and the entity is not
touched.

### D4 — Names: NFC, and no case or normalization twins

`safe_attachment_name` applies `unicodedata.normalize("NFC", name)`. The collision check
compares `casefold(NFC(name))` with the entity's existing entries:
- an exact match is an upsert;
- a match only after folding is `attachment_name_collision` (input).

Why: macOS APFS treats two such names as one file, while git and Linux treat them as two.

### D5 — The server makes LFS work in the vault repository

Before its first commit in a process, and at serve start, `GitHistory.lfs_ready()` calls
`git-porcelain`'s `lfs_setup(repo)`. That function:
1. Checks `git lfs version`. If it fails, history health reports `lfs_missing`, and the
   status carries the alert `lfs_missing`.
2. Writes the filter into the repository's local config:
   - `filter.lfs.process = git-lfs filter-process`;
   - `filter.lfs.clean` and `filter.lfs.smudge`;
   - `filter.lfs.required = true`, so a broken LFS fails `git add` instead of storing raw
     bytes.

   No LFS hooks are installed, and none are relied on. It touches no working-tree file.

Pointer files are filled by the sync: after downloading the objects (D6) it runs `git lfs
checkout`. A clone made before the filter existed holds pointers where the bytes should be,
and its first sync replaces them.

History health also reports `attributes_stale` when `.gitattributes` lacks the current
managed region. Only `a2kay init` writes the region (init-only-vaults), so the server reports
and does not rewrite.

When LFS is missing:
- A verb that would store a binary-named attachment in a git-tracked vault is refused with
  `lfs_missing` (policy), before any byte is written. Why not commit the rest and leave the
  binary out: the note's manifest would name bytes its commit lacks.
- The watcher, the sweep and boot recovery leave out every path whose `filter` attribute is
  `lfs` (one `git check-attr` call) and report it as skipped.

### D6 — Sync downloads and uploads LFS objects outside git's checkout

- Before a push: `git lfs push <remote> <branch>`, then `git push`. Nothing else would upload
  the objects, because no pre-push hook is installed. Both steps are idempotent: objects are
  content-addressed, and the ref moves last.
- Before a merge: `git fetch`, then `git lfs fetch <remote> <upstream>`, then the merge.
  - Why: a download failing inside the merge's checkout makes git restore the tree from
    `HEAD`, and with pointers in the tree that restore can itself fail. The result is a dirty
    tree with no `MERGE_HEAD`, which the conflict lock cannot see.
  - With the fetch done first, the checkout finds every object locally.
  - A failed LFS fetch is a remote failure, classified like a failed `git fetch`: the merge is
    skipped, and the next tick retries.
- One lock covers both remote operations. Why: a 1 GiB upload can outlast the 10-minute sync
  timer.
- A binary changed on two machines conflicts inside its pointer file, because LFS installs no
  merge driver. The conflict lock applies as for any file. `docs/deploy.md` says to resolve
  such a file with `git checkout --ours` or `--theirs` on that path, never by editing the
  pointer.

### D7 — The sweep does not cap LFS paths

The sweep leaves untracked files over 1 MiB uncommitted. For a path the LFS filter owns, only
a pointer enters git, so the cap does not apply there. Otherwise a hand-dropped 5 MB PDF would
stay out forever.

The watcher and the sweep stage by path, so git's clean filter sends hand-dropped binaries
through LFS without extra code.

A hand-dropped binary under a text name bypasses D2. `verify_attachments` reports it.

### D8 — `admin.verify_attachments(backfill=False)`

The verb walks every entity with an `attachments` list and reports per entry:
- `ok`;
- `missing`: no bytes;
- `mismatch`: SHA-256 differs from `sha256`, including an LFS pointer standing in for the
  bytes;
- `unhashed`: no `sha256`;
- `binary_as_text`: text-named bytes with a NUL.

It walks the attachment folders for `unrecorded` files, and reports the total bytes under
LFS-owned paths. Why that total: GitHub LFS storage only grows, and every replaced version
stays.

- The CLI exits non-zero on any entry that is not `ok`.
- `backfill` records `sha256` for `unhashed` entries whose bytes are present, through the
  entity store, as one commit.
- It is a CLI-only operator verb, marked write because `backfill` writes; without it the
  walk only reads.

### D9 — Projection checks the hash

`project_attachment` hashes the source before converting when the entry has `sha256`. A
mismatch sets `projection_status: failed` with reason `attachment_unverified`, and the managed
region is left unchanged.

The job still reads the file by path in the entity folder, because it runs in a sandbox
subprocess and bytes over 1 MiB cannot cross `ctx`.

### D10 — ADR 0041

`docs/adr/0041-attachments-in-git-through-lfs.md` records D1–D6 and the rejected options. It
amends ADR 0034's storage clause (always store the original): the original is always
committed; text as git content, binary through LFS.

### D11 — `git-porcelain` gains the LFS primitives

The shelf package gains:
- `lfs_available() -> bool`;
- `lfs_setup(repo) -> bool`;
- `lfs_checkout(repo)`;
- `lfs_push(repo, remote, ref)`;
- `lfs_fetch(repo, remote, ref)`;
- `lfs_paths(repo, paths) -> set[str]`, via `git check-attr filter`.

The remote calls raise `RemoteError` with the same classification as `push` and `fetch`.
a2kay pins a new tag.

## Rejected

- **A `keep` split, with latest-only bytes kept outside git** (the draft). The owner wants
  everything in history; raw call audio leaves the vault instead.
- **A trash folder.** Git keeps what a delete removes (ADR 0040).
- **A blob-store port.** See D3.
- **A per-path LFS list.** See D1.
- **A content-addressed store outside the entity folder.** Obsidian embeds resolve against the
  note's folder.

## Risks / Trade-offs

- [GitHub LFS storage only grows: every replaced version of a binary is kept] → verify prints
  the total; the owner watches the quota.
- [A pointer conflict edited by hand corrupts the file] → deploy docs, D6; verify reports
  `mismatch`.
- [UTF-16 text is refused under a text name] → attach under another extension.
- [`git-lfs` missing on a machine] → binary writes refused, history degraded, nothing raw.
- [A new clone shows pointers in Obsidian until its first sync] → the sync fills them; verify
  reports `mismatch` until then.
- [`**/attachments/**` catches an owner folder of that name] → its files go to LFS, which is
  safe.
- [The existing raw binaries in the new vault's history] → the Migration Plan.

## Migration Plan

1. Ship. Re-running `a2kay init` on a vault writes the new `.gitattributes` block; the owner's
   lines outside it are kept.
2. Old entries without `sha256` read as before. `a2kay admin verify_attachments --backfill`
   records their hashes.
3. The existing raw binaries in the new vault's history are the owner's call, before cutover
   (bead a2kay-4v1):
   - **(a) Rewrite history.** Recommended while the vault is pre-cutover and small (110 files,
     76 MB):
     1. `git lfs migrate import --everything` with the attachment-folder include and the
        text-extension exclude;
     2. `a2kay init`, so the managed block replaces migrate's own `.gitattributes` lines;
     3. `git lfs push --all origin`;
     4. `git push --force --all`;
     5. re-clone on every machine.
   - **(b) Forward only.** One commit of `git add --renormalize` over the attachment folders;
     old commits stay raw.

Rollback: the manifest key is additive, and old code ignores it. The attributes block can be
removed by hand. LFS pointers stay readable wherever `git-lfs` is installed.
