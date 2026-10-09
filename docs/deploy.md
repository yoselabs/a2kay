# Deploying a2kay as a container

a2kay ships as a self-contained image that serves its surfaces over HTTP, with
every ML/extension asset baked at build (ADR 0023). The container needs no
network at runtime.

Over `--transport http` the server runs a2kit 0.44's reconciled multiplex: the
**MCP surface under `/mcp`** and the **REST API surface under `/api`**. Narrow to
one with `--select 'surface=mcp'` (or `surface=api`). `stdio` transport is MCP
only and unchanged.

> Scope: this is the **image + offline serve** story. Remote exposure for
> claude.ai (auth / OAuth-DCR vs token, public ingress, multi-tenant) is a
> separate change with its own open ADRs.

## Build

```bash
docker build -t a2kay .
```

The build installs deps with a **CPU-only torch** wheel (a2kay forces CPU
accelerators; the GPU wheel is multi-GB) and runs `scripts/prefetch_assets.py`
to bake:

- the `bge-small-en-v1.5` embedding model,
- docling's document-conversion models,
- the DuckDB `fts` extension.

A build-time `offline_smoke.py` step fails the build if any asset did not bake.

## Run

```bash
docker run --rm -p 8000:8000 \
  -v /path/to/your/vault:/vault \
  -v a2kay-derived:/derived \
  -e A2KIT_CONFIG_HOME=/derived \
  a2kay
```

- **`/vault`** (mounted): your knowledge base. `serve` uses the working
  directory as the vault, and the image's `WORKDIR` is `/vault`. It must already be
  one: a clone of a vault repository, or a folder made one once with
  `docker run --rm -v /path/to/your/vault:/vault a2kay a2kay init`. On an empty or
  plain folder `serve` refuses with "not a knowledge base" and writes nothing.
- **`/derived`** (named volume): the graph/search/audit DuckDBs. Persisting it
  means the index survives restarts (no forced full rebuild).

The MCP endpoint is at `http://<host>:8000/mcp` and the REST API at
`http://<host>:8000/api`.

## Internal spoke (first-party jobs)

a2kit 0.44's internal spoke lets first-party, co-resident jobs call a2kay verbs
back into the single-writer core over a private Unix domain socket, without
traversing the public edge auth:

```bash
a2kay serve --transport http --internal-uds /run/a2kay/spoke.sock ...
```

The socket is created `0600` and is off-host-unreachable. Jobs authenticate with
a per-job **lease** (a2kay owns the lease table; the spoke validates each request
via `TokenAuth`), and the runtime serializes all writes at the one shared DuckDB
handle. **The default image enables the spoke** (`--internal-uds
/tmp/a2kay-spoke.sock` in the CMD), so the on-serve scheduler runs the bundled
jobs — reactive (change-triggered) and scheduled — out of the box.

Job **execution is gated by vault trust**, independently of the spoke: a
fresh/untrusted vault runs the scheduler loop but executes **nothing** — every
dispatch is refused before spawning. Grant trust after reviewing the bundled jobs:

```bash
docker exec <container> a2kay admin trust_vault
```

Trust is content-hash-pinned (`.a2kay/jobs/` hash recorded outside the vault), so
editing a job re-locks trust until you re-grant. To run **without** the job runner,
drop `--internal-uds` from the CMD. A bare local `a2kay serve` (outside Docker)
still needs the flag to run jobs — an app-declared default is a planned a2kit
follow-up.

## Index freshness

- **First run** lazily builds the search index on the first `search` call. Warm
  it explicitly with:
  ```bash
  docker exec <container> a2kay admin reindex
  ```
- **Agent edits** (via a2kay's `entity.*` verbs) keep the search index fresh
  incrementally — no full re-embed, no drift.
- **Out-of-band edits** (Obsidian) are **auto-detected under `serve`**:
  an on-serve filesystem watcher (`watchfiles`) notices `.md` changes and runs
  `reconcile` in-process (debounced), so the index refreshes and reactive jobs fire
  — no manual step. The watcher runs on every `serve` (freshness needs no spoke;
  reactive jobs off those edits still need `--internal-uds`). For a one-shot CLI
  context (no `serve`), run `a2kay admin reconcile` / `a2kay admin reindex` to pick
  edits up.

## History and the git remote

The vault is a git repository and the server owns its history (ADR 0040). Nothing
needs to be run by hand:

- **Every write is a commit**, made by the server with the caller as author
  (`mcp:<client>`, `job:<name>`, `cli`) and trailers naming the entity and trace.
- **Hand edits** (Obsidian) are committed by the watcher as "external edit".
- **First start** commits whatever was left uncommitted as one "recovered" commit;
  the **daily sweep** commits the rest of the tree (untracked files up to 1 MiB) and
  lists what it left out. Before the first start on an existing vault, add
  `.gitignore` lines for scratch, caches and dumps you never want in history.
- **Secret files** (`.env`, `.env.*`, `.envrc`, `*.pem`, `*.key`, `credentials`,
  `credentials.json`, `client_secret*.json`, `.npmrc`, `.pypirc`, `.netrc`,
  `.git-credentials`, SSH private keys such as `id_rsa`) are never committed. A verb
  refuses one by name before writing (`secret_file_name`); one put in the folder by hand
  is left uncommitted, and the menu bar and `a2kay status` say so. A name that only
  mentions a secret (`token-costs.md`, `secret-plan.pdf`) commits like any other.
- **The server syncs with the remote**: it pushes ~30 s after the last commit, and at
  start and every ~10 min it fetches, merges what another machine pushed (a
  fast-forward, or a merge commit when both sides wrote), re-indexes it and pushes.
  `A2KAY_HISTORY_REMOTE=off` keeps history local.
- **A merge conflict locks the knowledge base**: every verb refuses, reads included,
  and the menu bar and `a2kay status` say so. Fix the conflict markers in the named
  files in the vault folder — by hand, or with an AI that has file access — then run
  `a2kay sync`. No git commands are needed; `git merge --abort` also unlocks it.
- **Credentials for a daemon**: the macOS keychain is not available to launchd, so
  give the vault an SSH deploy key with write access and an `ssh` remote
  (`git remote set-url origin git@github.com:<owner>/<repo>.git`).
- **Operator commands**:
  ```bash
  a2kay sync                    # sync now: fetch, merge, re-index, push (through the server if it runs)
  a2kay admin history_status    # state, alerts, uncommitted paths by reason (server stopped)
  a2kay admin history_push      # push once now (server stopped)
  a2kay doctor                  # lint every file with the write rules; exit 1 on a problem (server stopped)
  ```
  Run `a2kay doctor` after anything that changed the vault's files without a2kay: a hand
  edit, a migration script, a new rule in the ontology.
  The menu bar's "Sync now" does what `a2kay sync` does. `a2kay status` shows the
  history state while the server runs. Never `git pull` into the vault by hand while
  the server runs; use `a2kay sync`.
- `A2KAY_SYNC_MODE` no longer exists; unset the variable.

### Attachments and git LFS

Attachments are committed with their entity (ADR 0041): text-named files (`md`, `txt`, `csv`,
`json`, `yaml`, …) as ordinary git content, every other file through **git LFS**.

- **Install `git-lfs`** on every machine that runs the server (`brew install git-lfs`). Nothing
  else: the server writes the LFS filter into the vault's own git config and uploads and
  downloads LFS objects itself. Without git-lfs, binary attachments are refused, and the status
  alerts `lfs_missing`.
- **Refresh `.gitattributes` after upgrading**: run `a2kay init` in the vault. The server reports
  a stale region (`attributes_stale`) and never rewrites it.
- **LFS storage only grows.** Every replaced version of a binary stays on the remote; GitHub
  bills LFS by stored GB. `a2kay admin verify_attachments` prints the bytes held in LFS.
- **A conflict on a binary** leaves conflict markers inside a small LFS pointer file. Never
  edit it: in the vault folder run `git checkout --ours <path>` (keep this machine's) or
  `git checkout --theirs <path>` (keep the remote's), then `a2kay sync`.
- **A new clone** shows pointer files where attachments should be until its first sync;
  `a2kay admin verify_attachments` lists them as `mismatch` until then.
- **Existing raw binaries** in older commits stay raw unless history is rewritten, once, before
  other machines clone: `git lfs migrate import --everything --include="**/*.attachments/**,**/attachments/**"`
  with an `--exclude` of the text extensions, then `a2kay init`, `git lfs push --all origin`,
  `git push --force --all`, and a fresh clone on every machine. Without a rewrite, the files
  move to LFS the next time they change.
- **Check the bytes**: `a2kay admin verify_attachments` (exit 1 on any problem);
  `--backfill` records hashes for entries written before hashes existed.

## Offline verification (without Docker)

```bash
HF_HUB_OFFLINE=1 uv run python scripts/offline_smoke.py
```

Loads the embedding model from the local HF cache and the DuckDB extensions from
the local extension dir, exactly as the runtime image does. A missing asset
raises `SearchAssetMissingError`.
