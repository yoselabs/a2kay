## Context

See proposal.md for motivation. Current state that shapes the approach:

- `services/files/attachments.py` (`AttachmentStore`) writes bytes with `write_bytes` into
  `{stem}.attachments/` (leaf) or `{dir}/attachments/` (container, beside `README.md`), the
  layout `core/attachments.attachments_dir` defines. The manifest entry is
  `{name, media_type, size, role}`; no hash.
- `VaultEntityStore.remove` (`services/files/store.py`) unlinks the `.md` only; the attachment
  folder is left orphaned. `move` relocates a container's whole folder; a leaf's sibling
  `*.attachments/` moves with `relocate`.
- `entity_store_memory.py` keeps bytes in a `dict[str, bytes]` with its own upsert logic — a
  second copy of the attachment rules.
- `core/layout.py` writes `.gitattributes` naming `raw/**`, `artifacts/**` (a dead layout) and a
  `.gitignore` only on a fresh vault.
- `bootstrap/jobs/project_attachment.py` opens the source file by path under the entity folder.
- `adopt_inbox` already computes a SHA-256 per dropped file and stores it as a top-level
  `sha256` field for dedup.
- Owner's vault: 57 GB, 52 GB of it `Calls/` audio (already gitignored); hundreds of tracked
  pdf/pptx/png up to 54 MB; a 6 MB genome VCF; `Assets/*` gitignored by owner convention.
- `server-owned-history` (lands first) provides the write scope: every vault writer enters it,
  reports exact touched paths, and the outermost scope commits them through the `History` port.
  Staging is by exact path, never `add -A`.

## Goals / Non-Goals

**Goals:**

- Critical attachments versioned; bulk attachments not; the choice declared per kind role.
- One contract for bytes; the engine holds the manifest only.
- Nothing a write removes is lost: in history, or in the trash.
- A clone plus a restored backup can be checked for completeness.

**Non-Goals:**

- Choosing, configuring or running the external backup (restic or other). The system only
  keeps `backup` bytes where a backup of the vault folder picks them up and records their hash.
- Served retrieval of large attachments over the wire (the 1 MiB wire ceiling is unchanged).
- Moving or rewriting any existing tracked blob, or rewriting history.
- Content-addressed deduplication across entities.
- Exposing storage class to the MCP consumer beyond the optional write override.

## Decisions

### D1 — A `BlobStore` port with five operations

`services/blob_store.py`:

```python
class StorageClass(StrEnum): HISTORY = "history"; BACKUP = "backup"

class BlobKey(BaseModel):          # where, in engine terms — never a filesystem path
    entity: EntityURI
    name: str                      # NFC, already guarded

class Stored(BaseModel):  size: int; sha256: str; storage: StorageClass
class Verdict(StrEnum):   OK, MISSING, MISMATCH, MISCLASSIFIED
class Check(BaseModel):   key: BlobKey; verdict: Verdict; actual_sha256: str | None

class BlobStore(Protocol):
    def put(self, key: BlobKey, data: bytes, storage: StorageClass) -> Stored: ...
    def get(self, key: BlobKey) -> bytes: ...
    def exists(self, key: BlobKey) -> bool: ...
    def move_to_trash(self, key: BlobKey) -> None: ...
    def verify(self, key: BlobKey, sha256: str | None, storage: StorageClass) -> Check: ...
```

- The file store resolves a `BlobKey` to a path through its placement; the port never sees
  one. Callers above `services/files` (routers, jobs, verify verb) see only keys.
- The 1 MiB wire-ceiling check stays where it is (`bytes_or_refuse`), reading size before
  `get`.
- Why five: they are the operations the specs need. `list` for "unrecorded" files in verify is
  a file-store walk over attachment folders, not a port operation — the memory store has no
  unrecorded files by construction.

Alternatives: keep bytes inside `AttachmentStore` with an `if storage == ...` branch —
rejected: two classes plus a test double is three implementations of one contract, which is
exactly what a port is for (AGENTS.md: two backends behind one surface return the same types).

### D2 — Three adapters

- `MemoryBlobStore` (`services/blob_store.py`) — dict keyed by `BlobKey`, trash is a second
  dict. Used by `entity_store_memory.py`, replacing its private bytes dict and duplicate
  upsert rules, and by the contract tests.
- `FolderBlobStore` (`services/files/blobs.py`) — the file implementation. Writes bytes
  atomically into the entity's attachment folder for **both** classes, then reports the
  touched path to the write scope with its class:
  - `history`: path is reported as *tracked* — the `History` adapter stages it with
    `git add --force` (the folder is gitignored, D4). If size > `LFS_THRESHOLD` (1 MiB) the
    path is also reported as *LFS* (D5).
  - `backup`: path is reported as *untracked* — never staged.
  One file adapter, class as data, because both classes put bytes in the same place; the
  difference is purely what history does with the path. The brief's "git/LFS adapter" and
  "backup-class adapter" are the two halves of this: the history half (force-stage + LFS
  attributes) lives with `GitHistory`; the backup half is "never report for staging, trash on
  removal". Tasks keep them as separate, separately tested units.
- The composition: `app.py` wires one `BlobStore` into the file store, next to the `History`
  adapter from `server-owned-history`. `NullHistory` (tests, memory) ignores the tracked/LFS
  flags.

### D3 — Class resolution and recording

Order: write override → `EntityType.attachment_storage[role]` → `backup`. The resolved class
is written into the manifest entry (`storage`), because verify, reclassify, move and delete
must know it without re-deriving it from a kind that may have changed since. `sha256` comes
from `put`'s `Stored`. Entry key order: `name, media_type, size, sha256, role, storage`
(the model's declaration order is the codec, AGENTS.md).

Default `backup` because the bulk of attachments by bytes is recordings; a wrong `backup` is
recoverable by reclassify, a wrong `history` has already been pushed.

### D4 — Ignore by folder, commit by path

The a2kay `.gitignore` block ignores `*.attachments/` and `attachments/` (the two real
attachment folder shapes). `history` bytes are force-added by exact path. Consequences:

- `backup` bytes can never be picked up by the `server-owned-history` daily "workspace"
  commit or by a human's `git add -A`.
- Files already tracked (the owner's hundreds of pdf/pptx) stay tracked: git keeps tracking a
  file after an ignore rule matches it. This is the migration (see Migration Plan).
- A new `history` file added by hand in Obsidian is ignored until the next write or
  `verify_attachments --backfill` records it. verify reports it `unrecorded`.

Alternative — per-file ignore lines for every `backup` file: rejected; thousands of lines,
churn on every write, and a missed line leaks a recording into history. Ignoring the folder
fails safe.

### D5 — LFS by exact path, derived from manifests

Git attributes match paths, not sizes, so "LFS above 1 MiB" cannot be a pattern. The
`.gitattributes` a2kay block carries a sub-section listing each `history` attachment whose
`size > LFS_THRESHOLD` as `<path> filter=lfs diff=lfs merge=lfs -text`. The list is derived:
after any write scope that touched an attachment folder (put, trash, move, reclassify), the
history adapter recomputes the sub-section from the manifests of the touched entities and
rewrites it with the managed-region primitive (`core/managed_region.replace_region`) before
staging. `.gitattributes` is staged in the same commit, so a pointer and its attribute land
together.

Startup check: `git lfs version`. Missing → any large `history` path is left unstaged,
`history.degraded` is set with reason `lfs_missing`, and verify lists it. Never commit the
large file raw — that is the one mistake a later LFS migration cannot undo without rewriting
history.

Threshold: a module constant `LFS_THRESHOLD = 1 MiB`, not config. Changing it affects only
later writes; an existing path is re-evaluated only on its next write or reclassify.

Alternatives: LFS for every `history` file — rejected: spends LFS quota and adds a
smudge dependency for small files that git handles fine. `git lfs track` from code — rejected:
it writes unmanaged lines outside the block and runs a subprocess per file.

### D6 — Delete and replace move bytes, never unlink

- `remove()` (entity delete): for each manifest entry, `history` bytes are deleted from the
  working tree and reported as removed paths, so the delete commit records them (recoverable
  at the parent commit, and on the remote); `backup` bytes go through `move_to_trash`. Then
  the folder, now empty, is removed. Unrecorded files found in the folder are trashed too —
  never left, never unlinked.
- Upsert with different bytes: a `backup` predecessor is trashed first; a `history`
  predecessor is simply overwritten (history has it). Same bytes (equal `sha256`): no write.
- Trash layout: `.a2kay/trash/<UTC yyyymmddThhmmssZ>/<vault-relative path>`; one timestamp per
  write scope. `.a2kay/trash/` is gitignored and, as part of `.a2kay/`, already outside every
  index (`core/vault_paths`). Nothing empties it.

### D7 — Names: NFC, and no case/normalization twins

`safe_attachment_name` adds `unicodedata.normalize("NFC", name)`. The collision check compares
`casefold(NFC(name))` against the existing entries of the same entity; an exact match is an
upsert, a folded-only match is `attachment_name_collision`. Why: macOS APFS is
case-insensitive and normalization-insensitive while git and Linux are not — two names that
differ only this way are one file on the owner's disk and two in the repo.

### D8 — Verify and reclassify are operator verbs

- `admin.verify_attachments(backfill: bool = False)` walks every entity with an `attachments`
  list via the file store, calls `BlobStore.verify` per entry, and walks attachment folders for
  `unrecorded` files. `misclassified` covers: a `backup` entry whose path is tracked in git, a
  `history` entry whose path is untracked. Output is a report model; exit code non-zero on any
  non-`ok`. `backfill` writes `sha256`/`storage` for `unhashed` entries through the entity store
  (one write scope → one commit, per `server-owned-history` batch).
- `admin.reclassify_attachment(type, id, name, storage)`: `backup → history` reports the path
  tracked (and LFS if large); `history → backup` reports the path for `git rm --cached` (the
  file stays on disk; earlier versions stay in history). Updates the entry; one commit.
- The owner's spelling "`a2kay admin attachments verify`" maps to `a2kay admin
  verify_attachments`: the CLI renders `<router> <verb>` and has no sub-groups.

### D9 — Projection checks the hash

`project_attachment` hashes the source file before converting when the entry has `sha256`; a
mismatch fails with `attachment_unverified`. It still reads the file by path in the entity
folder — the job runs in a sandbox subprocess and bytes over the 1 MiB wire ceiling cannot
travel through `ctx`. The path is stable because D2 keeps bytes in the entity folder in both
classes; the hash check is what keeps the job honest when the bytes behind that path are not
the real ones.

### D10 — ADR 0040

`docs/adr/0040-attachments-behind-a-blob-store.md` records D1–D6 and the rejected options
below. It amends ADR 0034's storage clause (always store the original) with *where*: the
original is always stored, in the class its kind says.

## Rejected

- **All attachments in git.** 52 GB of audio; the pack, clone and push become unusable, and
  LFS quota on GitHub is paid per GB.
- **All attachments out of git.** The owner wants critical files (DNA data, original source
  documents) versioned and on the remote with the notes that cite them.
- **A content-addressed store outside the entity folder** (`.a2kay/blobs/<sha>`). Breaks
  portability: Obsidian embeds and links resolve against the note's folder, and a vault copied
  without the store is a vault of dangling links.

## Risks / Trade-offs

- [LFS needs GitHub LFS quota and `git-lfs` on every machine that commits] → only `history`
  files above 1 MiB use it; startup check degrades instead of committing raw; verify reports.
- [LFS pointer files in Obsidian — a clone without `git lfs pull`, or with
  `GIT_LFS_SKIP_SMUDGE`, shows 130-byte text files where PDFs should be] → verify reports them
  `mismatch`; projection refuses them (D9); the owner's working machine smudges by default.
- [Moving an attachment between classes] → only by the explicit verb; `history → backup` keeps
  old versions in history by design (no purge); `backup → history` on a large file needs LFS.
- [Moving an entity with large `history` files] → the LFS sub-section is derived and rewritten
  in the same commit (D5); a scenario pins it.
- [Existing tracked pdf/pptx in the owner's vault — hundreds, up to 54 MB, committed raw] →
  left as they are; see Migration Plan. The folder ignore rule does not untrack them.
- [An owner folder named `attachments/` that is not a2kay's gets ignored] → files already
  tracked there stay tracked; verify reports new ones `unrecorded`; a vault with such a folder
  can rename it. Accepted: the container layout owns that name.
- [Trash grows without bound] → it is outside git and indexes; the operator empties it by hand.
  A size line in the operator status is a follow-up, not this change.
- [`backup` bytes are only as safe as the external backup] → that is the class's contract;
  the manifest hash plus verify make a failed restore visible instead of silent.
- [Hashing large files on write] → one pass over bytes already in memory (the store cap is
  1 GiB); verify is an operator verb, not on the request path.
- [Conflict with `server-owned-history` on `vault-layout`] → both changes modify "Git bootstrap
  files ship in the vault". This change archives second and must re-copy that requirement from
  the post-`server-owned-history` main spec before archiving (the sync paragraph here is the
  current text, not a decision).

## Migration Plan

1. Ship with default `backup`; no kind in the bundled packs declares `attachment_storage`.
2. On first start after upgrade the layout writes the managed blocks into the existing
   `.gitignore`/`.gitattributes`. Already-tracked attachments stay tracked and committed raw —
   the class decides only new writes and explicit reclassification. No history rewrite.
3. Old manifest entries read as `backup` without `sha256`. `a2kay admin verify_attachments
   --backfill` records hashes and classes; entries whose file is tracked get `history`, others
   `backup`, so the manifest matches what git already holds.
4. The owner marks critical roles `history` in the vault's kinds; new writes follow.
   Reclassifying older critical files is explicit, per file.
5. The vault migration (bead a2kay-e2l) follows this change and may batch-reclassify.

Rollback: the manifest keys are additive and old code ignores them; the ignore block can be
removed by hand; nothing was untracked or rewritten.

## Open Questions

- Whether the kernel `dropped_file` kind's `source` role should be `history`: the drop folder
  is the documented path for >10 MB irreplaceables (genome VCFs). Defaults to `backup` here;
  the owner sets it in the vault's ontology without a code change.
