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

- Critical attachments keep every version; bulk attachments keep only the latest; the choice
  declared per kind role, with a file-type default.
- Audio, video and binary bytes never enter the repository itself; a binary marked
  `all_versions` goes through git LFS.
- One contract for bytes; the engine holds the manifest only.
- Nothing a write removes is lost: in history, or in the trash.
- `latest` bytes are covered by a real backup, and a clone plus a restored backup can be
  checked for completeness.

**Non-Goals:**

- Served retrieval of large attachments over the wire (the 1 MiB wire ceiling is unchanged).
- Moving or rewriting any existing tracked blob, or rewriting history.
- Content-addressed deduplication across entities.
- Exposing `keep` to the MCP consumer beyond the optional write override.

## Decisions

### D1 — A `BlobStore` port with five operations

`services/blob_store.py`:

```python
class Keep(StrEnum): ALL_VERSIONS = "all_versions"; LATEST = "latest"

class BlobKey(BaseModel):          # where, in engine terms — never a filesystem path
    entity: EntityURI
    name: str                      # NFC, already guarded

class Stored(BaseModel):  size: int; sha256: str; keep: Keep
class Verdict(StrEnum):   OK, MISSING, MISMATCH, MISCLASSIFIED
class Check(BaseModel):   key: BlobKey; verdict: Verdict; actual_sha256: str | None

class BlobStore(Protocol):
    def put(self, key: BlobKey, data: bytes, keep: Keep) -> Stored: ...
    def get(self, key: BlobKey) -> bytes: ...
    def exists(self, key: BlobKey) -> bool: ...
    def move_to_trash(self, key: BlobKey) -> None: ...
    def verify(self, key: BlobKey, sha256: str | None, keep: Keep) -> Check: ...
```

- The file store resolves a `BlobKey` to a path through its placement; the port never sees
  one. Callers above `services/files` (routers, jobs, verify verb) see only keys.
- The 1 MiB wire-ceiling check stays where it is (`bytes_or_refuse`), reading size before
  `get`.
- Why five: they are the operations the specs need. `list` for "unrecorded" files in verify is
  a file-store walk over attachment folders, not a port operation — the memory store has no
  unrecorded files by construction.
- `keep` is named by what the owner can restore (every version, or the latest), not by the
  mechanism (git, LFS, restic). The mechanism is the adapter's business.

Alternatives: keep bytes inside `AttachmentStore` with an `if keep == ...` branch —
rejected: two settings plus a test double is three implementations of one contract, which is
exactly what a port is for (AGENTS.md: two backends behind one surface return the same types).

### D2 — Three adapters

- `MemoryBlobStore` (`services/blob_store.py`) — dict keyed by `BlobKey`, trash is a second
  dict. Used by `entity_store_memory.py`, replacing its private bytes dict and duplicate
  upsert rules, and by the contract tests.
- `FolderBlobStore` (`services/files/blobs.py`) — the file implementation. Writes bytes
  atomically into the entity's attachment folder for **both** settings, then reports the
  touched path to the write scope with its `keep`:
  - `all_versions`: path is reported as *tracked* — the `History` adapter stages it with
    `git add --force` (the folder is gitignored, D4). A binary file (D3a) is also reported as
    *LFS* (D5).
  - `latest`: path is reported as *untracked* — never staged.
  One file adapter, `keep` as data, because both settings put bytes in the same place; the
  difference is purely what history does with the path. The brief's "git/LFS adapter" and
  "out-of-git adapter" are the two halves of this: the `all_versions` half (force-stage + LFS
  attributes) lives with `GitHistory`; the `latest` half is "never report for staging, trash on
  removal", with restic (D11) as its backup. Tasks keep them as separate, separately tested
  units.
- The composition: `app.py` wires one `BlobStore` into the file store, next to the `History`
  adapter from `server-owned-history`. `NullHistory` (tests, memory) ignores the tracked/LFS
  flags.

### D3 — `keep` resolution and recording

Order: write override (`attachment_keep`) → the kind's role declaration
(`attachment_roles[role].keep`) → the file-type default (D3a). The resolved value is written
into the manifest entry (`keep`), because verify, `set_attachment_keep`, move and delete must
know it without re-deriving it from a kind that may have changed since. `sha256` comes from
`put`'s `Stored`. Entry key order: `name, media_type, size, sha256, role, keep` (the model's
declaration order is the codec, AGENTS.md).

Ontology shape: `attachment_roles: {source: {keep: all_versions}}` — a role declaration that
carries `keep`, so later role properties have a home.

Defaults: text → `all_versions` (small, diffable, git handles it); audio, video and every other
binary → `latest`. The owner rule: audio, video and binary files do not go into the repository
itself; LFS is fine for binaries explicitly marked `all_versions`. A wrong `latest` is
recoverable by `set_attachment_keep`; a wrong `all_versions` binary has already been pushed.

### D3a — Text vs binary

One function, `is_text(media_type, head: bytes) -> bool`, in `core/attachments.py`:

- Textual media type: `text/*`, `application/json`, `application/yaml`, `application/x-yaml`,
  `application/xml`, `application/toml`, `application/x-ndjson`, and any `+json`/`+xml`
  suffix type. `text/csv`, `text/markdown`, `text/plain` fall under `text/*`.
- And the first 8 KiB contain no NUL byte (catches a binary mislabelled as text).
- Anything else is binary.

It decides the default `keep` at write time and, for `all_versions` files, whether the path
goes through LFS. At derive time (D5) the head is read from the working-tree file.

### D4 — Ignore by folder, commit by path

The a2kay `.gitignore` block ignores `*.attachments/` and `attachments/` (the two real
attachment folder shapes). `all_versions` bytes are force-added by exact path. Consequences:

- `latest` bytes can never be picked up by the `server-owned-history` daily "workspace"
  commit or by a human's `git add -A`.
- Files already tracked (the owner's hundreds of pdf/pptx) stay tracked: git keeps tracking a
  file after an ignore rule matches it. This is the migration (see Migration Plan).
- A new file added by hand in Obsidian is ignored until the next write or
  `verify_attachments --backfill` records it. verify reports it `unrecorded`.

Alternative — per-file ignore lines for every `latest` file: rejected; thousands of lines,
churn on every write, and a missed line leaks a recording into history. Ignoring the folder
fails safe.

### D5 — LFS by exact path, derived from manifests

Git matches attributes by path, not by content, so "LFS for binaries" cannot be a pattern
over the attachment folders without also catching text. The `.gitattributes` a2kay block
carries a sub-section listing each binary `all_versions` attachment as
`<path> filter=lfs diff=lfs merge=lfs -text`. Every binary `all_versions` file goes through
LFS; there is no size threshold. The list is derived: after any write scope that touched an
attachment folder (put, trash, move, `set_attachment_keep`), the history adapter recomputes
the sub-section from the manifests of the touched entities and rewrites it with the
managed-region primitive (`core/managed_region.replace_region`) before staging. Every path it
lists for a touched entity is staged in the same commit together with `.gitattributes`, so a
pointer and its attribute land together and no listed path is left dirty.

Startup check: `git lfs version`. Missing → any binary `all_versions` path is left unstaged,
`history.degraded` is set with reason `lfs_missing`, and verify lists it. Never commit a
binary raw — that is the one mistake a later LFS migration cannot undo without rewriting
history.

Alternatives: a size threshold (LFS above 1 MiB) — rejected by the owner: binaries do not
belong in the repository at any size. `git lfs track` from code — rejected: it writes unmanaged
lines outside the block and runs a subprocess per file.

### D6 — Delete and replace move bytes, never unlink

- `remove()` (entity delete): for each manifest entry, `all_versions` bytes are deleted from
  the working tree and reported as removed paths, so the delete commit records them
  (recoverable at the parent commit, and on the remote); `latest` bytes go through
  `move_to_trash`. Then the folder, now empty, is removed. Unrecorded files found in the folder
  are trashed too — never left, never unlinked.
- Upsert with different bytes: a `latest` predecessor is trashed first; an `all_versions`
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

### D8 — Verify and `set_attachment_keep` are operator verbs

- `admin.verify_attachments(backfill: bool = False)` walks every entity with an `attachments`
  list via the file store, calls `BlobStore.verify` per entry, and walks attachment folders for
  `unrecorded` files. `misclassified` covers: a `latest` entry whose path is tracked in git, an
  `all_versions` entry whose path is untracked. Output is a report model; exit code non-zero on
  any non-`ok`. `backfill` writes `sha256`/`keep` for `unhashed` entries through the entity
  store (one write scope → one commit, per `server-owned-history` batch).
- `admin.set_attachment_keep(type, id, name, keep)`: `latest → all_versions` reports the path
  tracked (and LFS if binary); `all_versions → latest` reports the path for `git rm --cached`
  (the file stays on disk; earlier versions stay in history). Updates the entry; one commit.
- The owner's spelling "`a2kay admin attachments verify`" maps to `a2kay admin
  verify_attachments`: the CLI renders `<router> <verb>` and has no sub-groups.
- A bad `keep` value on any surface is `invalid_attachment_keep` until `error-catalogue`
  maps it to `invalid_argument` (`argument`, `allowed=["all_versions","latest"]`).

### D9 — Projection checks the hash

`project_attachment` hashes the source file before converting when the entry has `sha256`; a
mismatch fails with `attachment_unverified`. It still reads the file by path in the entity
folder — the job runs in a sandbox subprocess and bytes over the 1 MiB wire ceiling cannot
travel through `ctx`. The path is stable because D2 keeps bytes in the entity folder for both
settings; the hash check is what keeps the job honest when the bytes behind that path are not
the real ones.

### D10 — ADR 0040

`docs/adr/0040-attachments-behind-a-blob-store.md` records D1–D6, D11 and the rejected options
below. It amends ADR 0034's storage clause (always store the original) with *how long*: the
original is always stored, keeping what its `keep` says.

### D11 — `latest` bytes get a real backup

Today nothing backs up out-of-git bytes: the owner's `Calls/` folder (52 GB) is gitignored
and covered by no backup. `latest` is only honest with one, so this change sets it up: a
restic job on the owner's host that backs up the vault's gitignored attachment folders and
`Calls/` to a restic repository off the machine, scheduled daily, with a documented restore
and a restore test that `verify_attachments` then checks. Host configuration (repository,
credentials, schedule) lives in the operator's deployment, not in a2kay code; a2kay's part is
that `latest` bytes stay at stable paths inside the vault folder and their `sha256` is in git.

### D12 — Drop-folder files follow the same defaults

`adopt_inbox` attaches each dropped file to a `dropped_file` entity through the normal write
path, so `keep` resolves the same way: the `dropped_file` kind's `source` role, else the
file-type default. A compressed genome file (`.vcf.gz`) is binary → `latest`, unless the kind
declares `source: {keep: all_versions}`, in which case it goes through LFS.

## Rejected

- **All attachments in git.** 52 GB of audio; the pack, clone and push become unusable, and
  LFS quota on GitHub is paid per GB.
- **All attachments out of git.** The owner wants critical files (DNA data, original source
  documents) versioned and on the remote with the notes that cite them.
- **Binaries in plain git below a size threshold.** The owner rule: binary bytes do not go
  into the repository itself.
- **Naming the setting by mechanism (`history`/`backup`).** The owner chooses what can be
  restored; git, LFS and restic are how, and may change.
- **A content-addressed store outside the entity folder** (`.a2kay/blobs/<sha>`). Breaks
  portability: Obsidian embeds and links resolve against the note's folder, and a vault copied
  without the store is a vault of dangling links.

## Risks / Trade-offs

- [LFS needs GitHub LFS quota and `git-lfs` on every machine that commits] → only binary
  `all_versions` files use it (approved by the owner); startup check degrades instead of
  committing raw; verify reports.
- [LFS pointer files in Obsidian — a clone without `git lfs pull`, or with
  `GIT_LFS_SKIP_SMUDGE`, shows 130-byte text files where PDFs should be] → verify reports them
  `mismatch`; projection refuses them (D9); the owner's working machine smudges by default.
- [Changing `keep` on an existing attachment] → only by the explicit verb;
  `all_versions → latest` keeps old versions in history by design (no purge);
  `latest → all_versions` on a binary needs LFS.
- [Moving an entity with binary `all_versions` files] → the LFS sub-section is derived and
  rewritten in the same commit (D5); a scenario pins it.
- [Existing tracked pdf/pptx in the owner's vault — hundreds, up to 54 MB, committed raw] →
  past commits are left as they are; see Migration Plan. The folder ignore rule does not
  untrack them.
- [An owner folder named `attachments/` that is not a2kay's gets ignored] → files already
  tracked there stay tracked; verify reports new ones `unrecorded`; a vault with such a folder
  can rename it. Accepted: the container layout owns that name.
- [Trash grows without bound] → it is outside git and indexes; the operator empties it by hand.
  A size line in the operator status is a follow-up, not this change.
- [`latest` bytes are only as safe as the restic backup] → D11 sets it up; the manifest hash
  plus verify make a failed restore visible instead of silent.
- [A text file mislabelled or a binary mislabelled as text] → the NUL sniff (D3a) catches the
  common case; the owner can override per write or per role.
- [Hashing large files on write] → one pass over bytes already in memory (the store cap is
  1 GiB); verify is an operator verb, not on the request path.
- [Conflict with `server-owned-history` on `vault-layout`] → both changes modify "Git bootstrap
  files ship in the vault". This change archives second and must re-copy that requirement from
  the post-`server-owned-history` main spec before archiving (the sync paragraph here is the
  current text, not a decision).

## Migration Plan

1. Ship with the file-type defaults; no kind in the bundled packs declares a role `keep`.
2. On first start after upgrade the layout writes the managed blocks into the existing
   `.gitignore`/`.gitattributes`. Already-tracked attachments stay tracked; their past commits
   stay raw. No history rewrite.
3. Old manifest entries without `keep` read by the file-type default and without `sha256`.
   `a2kay admin verify_attachments --backfill` records hashes and `keep`: entries whose file is
   tracked get `all_versions`, others `latest`, so the manifest matches what git already holds.
   Backfill writes no LFS line and stages no bytes; a tracked raw binary moves to an LFS pointer
   on its entity's next write (D5), in a normal commit.
4. The owner marks critical roles `all_versions` in the vault's kinds; new writes follow.
   Changing `keep` on older critical files is explicit, per file.
5. The restic job (D11) is running and one restore has been checked with verify before any
   tracked file is moved to `latest`.
6. The vault migration (bead a2kay-e2l) follows this change and may batch-change `keep`.

Rollback: the manifest keys are additive and old code ignores them; the ignore block can be
removed by hand; nothing was untracked or rewritten.
