# Running one a2kay server for many sessions

a2kay owns its derived state (the graph, search, embed-cache and run-history SQLite files, and the
audit log, all under the config home) with a **single-writer** lock. If every
Claude Code session launches its own a2kay subprocess, the second one to open the stores is
refused and the session shows `Failed to reconnect to a2kay: -32000`.

The fix is the model a2kay commits to in [`design/philosophy.md`](design/philosophy.md) §6:
**one owning process per instance; every client attaches.** You run one long-lived server;
all your Claude Code sessions attach to it over loopback HTTP. One writer, no collision,
parallel sessions "just work."

## The fastest path: run it as the menu-bar app

The manual steps below are the mechanism; the **menu-bar app** is the ergonomic front for
them. Build the dev bundle and launch it — starting the app *is* starting the owning server:

```bash
uv run just app      # builds dist/a2kay.app (+ dist/a2kay.dmg)
open dist/a2kay.app
```

An `a2kay` icon appears in the menu bar. It owns the daemon for its lifetime; its menu gives
you **Copy .mcp.json snippet** (the canonical recipe — see §3), **Copy token**, **Restart**
(offered on version skew or conflict), **Start at login** (the always-on toggle — see §5),
**Open logs**, and **Quit** (a graceful, ordered shutdown). The icon reflects health at a
glance (`●` up · `⚠` down · `⇡` skew · `⛔` owner-conflict). The app **self-heals**: if the
serve child crashes it is auto-restarted (backoff-capped) so sessions do not see a `-32000`
for a transient death. This is a dev artifact: ad-hoc signed (right-click → Open the first
time), and it shells out to *this* checkout via `uv` — so a recipient needs the checkout +
uv. See [`packaging/macos/build_app.sh`](../packaging/macos/build_app.sh).

The rest of this doc is the equivalent by hand — useful for a headless box, CI, or when you
want the server without the GUI.

## 1. Start the server (once)

In a terminal you keep open (or the menu-bar app above, or a background service):

```bash
a2kay serve --transport http --port 8000
```

This process owns the SQLite stores, the file watcher, and the job scheduler for its
lifetime. `stdio` remains the default transport for the legacy single-session config; the
shared server is the `--transport http` mode.

## 2. Get the token

The agent surface binds `127.0.0.1`, which any same-host process can dial, so it is gated by
a per-instance token. It is minted once to a `0600` file under the instance's derived root
and is stable across restarts:

```bash
export A2KAY_TOKEN=$(a2kay token)
```

Put that `export` in your shell profile so every session inherits it.

## 3. Point Claude Code at it

Don't hand-write this block — generate the canonical recipe and paste it into your project's
`.mcp.json` (or `~/.claude.json`), replacing the stdio a2kay entry:

```bash
a2kay snippet --port 8000        # or the app's "Copy .mcp.json snippet"
```

It emits the exact `http` entry with the token **already resolved and inlined**, so it
attaches with no further edits:

```json
{
  "mcpServers": {
    "a2kay": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp/",
      "headers": { "X-A2kay-Token": "<your instance token>" }
    }
  }
}
```

Prefer to keep the secret out of `.mcp.json`? Use the env-indirection form instead —
`"X-A2kay-Token": "${A2KAY_TOKEN}"` with `export A2KAY_TOKEN=$(a2kay token)` from §2 in your
shell profile. Both survive a server restart unchanged (the token is stable). A non-default
instance keys under `a2kay-<instance>` so several daemons can coexist in one file.

Open as many Claude Code sessions as you like — every one attaches to the single server. Each
session's writes are audited under its own principal (the MCP session id), so provenance stays
per-session even though they share one process.

## 4. When something is wrong

Claude Code renders a down or unreachable server as an opaque `-32000`. To see what is actually
happening, ask a2kay:

```bash
a2kay status --port 8000
```

- **Server up** → prints the URL and the running version.
- **Nothing listening** → prints `no server reachable … — start one with: a2kay serve
  --transport http --port 8000` and exits non-zero. That is your "start a2kay first."
- **Your checkout is newer than the running server** (you `git pull`ed while it was up) → prints
  a version-skew message telling you to **restart the server** to pick up your code. a2kay never
  auto-restarts a server other sessions may be attached to.
- **Another process already owns the vault** (a stray `serve`, or a second app) → the child exits
  with an owner-conflict; the menu shows `⛔` "another owner already holds this vault — quit it,
  then Restart." A respawn cannot win the single-writer lock, so the supervisor does **not**
  auto-restart it — quit the other owner first.

### A slow find

Each `find` with text writes one line to the server log (logger `a2kay.startup`, level INFO):

```text
find: stages embed_ms=31 fts_ms=45 vector_ms=178 fuse_ms=1 graph_ms=2 rerank1_docs=30 rerank1_ms=800 rerank2_docs=12 rerank2_ms=1500 enrich_ms=4 other_ms=40 total_ms=2601
```

Every key is always present (`0` for a stage the find did not run). The stages do not overlap, so they add up to
`total_ms`; `other_ms` is what no stage claims (the index-built check, owner and name lookups, counts, the loop). A list
find without text logs the line too, with zeros. Each question of a `queries=` batch logs its own. `rerank1` and `rerank2`
are the small and the main cross-encoder, with the passages each read. The reply carries none of it.

While the server is idle it keeps the models and the index warm: every 120 s with no find running or finished in that
long, it embeds one query, scores one short pair per reranker, scans the vectors and reads the keywords (a fraction of a
core-second, mostly the vector scan), so the first find after a long idle does not pay to bring them back.
`A2KAY_KEEP_WARM` changes it: `off`, `false`, `no` or `0` stop it; a number of seconds sets the cadence (at least 10);
unset, `on`, `true` or `yes` is 120. Any other value (`disabled`, a negative number) is logged as a warning at start and
read as 120.

## 5. Keep it always-on (login item + self-heal)

Install a2kay for the login item with `just install-owner` (or `scripts/install_owner.py`), never a bare
`uv tool install`: that resolves the dependencies afresh and ignores `uv.lock`, so the server would run other
versions than the gate and the evals test (onnxruntime 1.31.0 against the locked 1.20.1, a2kay-spf5). The script
passes the lock's pins to `uv tool install` as constraints. `a2kay status`, the server's startup log and its
`/healthz` (`lock`) say when the environment differs from the lock. The container image installs from the lock
by construction (`uv pip sync` of a `pylock.toml` exported from it) and ships no `uv.lock`, so it reports
`not checked`.

Two layers keep the owner up so many sessions never hit `-32000` for a dead daemon:

- **Layer 1 — the supervisor keeps the *serve child* alive.** A crash/kill is auto-restarted
  under capped exponential backoff and a rolling restart budget; a genuine crash-loop stops at
  the budget and settles a legible `down` ("restart budget exhausted") instead of storming.
- **Layer 2 — a LaunchAgent keeps the *supervisor* alive** across logout/reboot. Install it with
  the menu's **Start at login**, or headlessly:

  ```bash
  a2kay owner-login-item install --vault /path/to/vault   # writes + loads the LaunchAgent
  a2kay owner-login-item status                            # installed? loaded?
  a2kay owner-login-item stop                              # pauses the server (launchd restarts a killed one)
  a2kay owner-login-item start                             # resumes it
  a2kay owner-login-item uninstall                         # unloads + removes it
  ```

  The plist runs `<python> -m a2kay.menubar.app` with the interpreter a2kay is installed in
  (the locked `uv tool` from `just install-owner`, or a checkout's venv), with `RunAtLoad` + `KeepAlive`, pinned to
  `--vault`, and a `PATH` that adds the folders holding `git`, `git-lfs` and `claude` to launchd's default. `launchd → supervisor → serve child` — each layer keeps the
  next one alive.

**Restart / no-restart matrix:**

| Verdict | State | Auto-restart? |
|---|---|---|
| child crashed / killed / OOM | `down` | yes (backoff-capped) |
| startup timed out | `down` | yes (counts against budget) |
| owner-conflict (another owner holds the lock) | `conflict` | no — quit the other owner |
| version-skew (checkout newer than server) | `skewed` | no — restart deliberately |

## Updating the Mac

Run `scripts/mac-update.sh` in the Mac's checkout. It fast-forwards to `origin/main`, reinstalls a2kay at the locked versions (`scripts/install_owner.py`), restarts the
daemon, waits for the server, and then verifies the restarted server: it must report the checkout's own build (a
launchd-restarted old install shows another commit) and `a2kay status` must show the vault's format and the one this
a2kay reads. A vault migrated elsewhere (`a2kay migrate`, ADR 0051) is refused by an older a2kay and never synced by
it, so update first, then restart; a vault the new code finds in an older format needs `a2kay migrate` once.

## Run it in a container

One image serves one vault (ADR 0066): `ghcr.io/yoselabs/a2kay:sha-<short>`, built from
`Dockerfile` on every push to `main` by `.github/workflows/image.yml`, which smoke-runs it,
publishes `compose.yml` under the same tag (`ghcr.io/yoselabs/a2kay-compose:sha-<short>`) and
deploys it on the homelab. The container runs `a2kay serve --transport http --host 0.0.0.0 --port
8000` under `tini`, as the non-root user `a2kay`; `docker stop` sends SIGTERM and the server shuts
down gracefully (compose gives it 30 s).

**Environment.** `compose.yml` requires the four deployment values; the rest are image defaults:

| Variable | Meaning |
|---|---|
| `A2KAY_AUTH` | `token` (the default when unset: the agent-token gate) or `network` (no token; only behind a private network with a login in front) |
| `A2KAY_LOOP_LAG_THRESHOLD` | seconds the event loop may be late before the server logs a stall with the stage and each thread's top frames (default `0.5`) |
| `A2KAY_ALLOWED_HOSTS` | comma-separated host names the server answers to besides loopback (Host/Origin protection) |
| `A2KAY_VAULT_REMOTE` | the vault's git remote over SSH; an empty vault volume is cloned from it, never initialised |
| `A2KAY_VAULT_SSH_KEY` | a deploy key with write access to that one repository; the clone and every sync use it |
| `A2KAY_VAULT_SSH_KEY_FILE` | the same key as the path of a file (a compose secret, `/run/secrets/...`), read at start; it keeps the key out of `docker inspect`. An ssh remote needs one of the two (an https remote needs none): neither is refused, both is refused, an unreadable or empty file is refused with its path |
| `A2KAY_VAULT=/data/vault`, `A2KAY_CONFIG_HOME=/data/config`, `HF_HOME=/data/models` | the container's paths (image defaults) |
| `A2KAY_HISTORY_REMOTE=auto` | sync pulls and pushes when the vault has an upstream (`off` keeps history local) |

**Volumes.** `/data/vault` holds the vault, a git clone. `/data/models` holds the embedder and the
reranker, pulled once per volume, never baked into the image. `/data/config` is the config home:
the derived indexes (`a2kay/<instance>/`, rebuilt from the vault when missing), the agent token and
the job-trust store. The indexes cannot sit in a volume of their own: they live under the config
home's instance folder, so dropping `/data/config` costs a cold reindex and a new token.

**Operator acts** need no flags, the paths being the image's defaults:

```bash
docker exec a2kay a2kay sync
docker exec a2kay a2kay admin trust_vault
docker exec a2kay a2kay token          # only in auth mode token
```

**Health.** The image's healthcheck runs `a2kay health --port 8000`, which prints `/healthz`:
200 when ready, 503 with the stage it waits for (cloning, pulling models, indexing n of m, a
conflict lock) otherwise. `docker inspect --format '{{json .State.Health}}' a2kay` shows the last
answers; `docker logs a2kay` shows the same stages as they start and end. A cold start (clone,
model pull, index) has 45 minutes before a failing check counts ("Running on a VPS" says why).

The `search` block says how much of the index is embedded (ADR 0073), and is always there, zeroed until the first count:
`search.coverage` is `total`, `embedded`, `pending`, `skipped` (chunks of a kind in `embed_skip`), `percent`
(embedded of embedded plus pending), `pass` (`waiting`, `restoring` cached vectors in bulk after a rebuild, `embedding`, `yielding` to a find, `idle`), `batch_in_flight`,
`last_batch_at` and `last_query` (`wait_ms`, `run_ms`, `behind_batch`: how long the last find's query embedding waited
behind a batch; approximate). The counts are a snapshot taken after each batch, so a count may lag a write by up to a
minute. `a2kay status` prints one line of it, and the log says `embedding: n of m` every minute.

**Rollback** is a deploy of an earlier build: dispatch the workflow on `main` with that commit
(`gh workflow run image.yml --ref main -f ref=<earlier sha>`). The cached build tags it
`sha-<that commit>` and the homelab deploys it; the homelab also records the version in its
placement, so editing `version` there is the same rollback from the other side.

**Build speed.** A push that changes only `src/` rebuilds three small layers (the project files,
`src/`, its editable install); the dependency layer (docling, onnxruntime, llama.cpp, all
wheels, ~0.46 GB of site-packages since torch left it, a2kay-d7za) is rebuilt only when the runtime dependency set changes, which `uv export` in the
Dockerfile's `lock` stage decides, so a `pyproject.toml` edit to linter settings or a dev-only lock
change reuses it. Measured on the GitHub runner before this layout: an empty cache took 10m20s,
8m30s of it the build (4m48s compiling llama-cpp-python, now a prebuilt wheel); a rebuild with
nothing changed took 1m03s, of which 39 s is the smoke run pulling the image. To read a run:

- `gh run view <id> --log` and look for `CACHED` next to each Dockerfile step in the build log;
  `uv pip sync` CACHED means the dependency layer was reused.
- The step **Layers and the dependency cache** prints every layer of the new image and of `main`
  (size, digest, the step that made it) and fails the run when uv.lock and the Dockerfile are
  `main`'s but the dependency layer is a different blob: a cache miss that would cost minutes per
  push (`scripts/image_layers.py`). Dispatching with `-f base=<tag>` compares with another build.
- A branch build reads `main`'s cache (`:buildcache`) and writes its own (`:buildcache-<branch>`),
  so it never evicts what the next `main` build reads.

**Owner prerequisites**, once: the repository secrets `HOMELAB_DEPLOY_APP_ID` and
`HOMELAB_DEPLOY_APP_KEY` (homelab `docs/runbooks/onboard-app-repo.md`; until they exist the deploy
job is skipped and the build stays green), and both packages (`a2kay`, `a2kay-compose`) made
public after their first push, since the homelab pulls anonymously.

## Backup and restore

The vault's files and their git history are the truth; the remote (`A2KAY_VAULT_REMOTE`) is its
backup. Everything in `/data/config` is derived or can be granted again. Pinned by
`tests/usecases/owner/restore_after_losing_state.feature`, `repair_derived_state.feature` and
`tests/usecases/index/restart_and_edit_embed_only_what_changed.feature`.

**Back up:** the vault's git remote, kept pushed (`docker exec a2kay a2kay sync`; the server also pushes on its own).
Optionally `embed-cache.sqlite` from the config volume, copied while the server is stopped: it is the one derived file
that is expensive to recompute. The rest is not worth a backup.

| in `/data/config` (`a2kay/<instance>/`) | lost with the volume | cost |
|---|---|---|
| `graph.sqlite`, `search.sqlite` | rebuilt from the vault at start; find answers lexically once the index is built | minutes |
| `embed-cache.sqlite` | the vectors; every chunk is embedded again | with the cache, ~10 min (73 s to 2.3 min measured for 131k chunks, ADR 0073); without it, first useful coverage (newest 25%) in 0.8-1.5 h and full coverage in 3-6 h (GGUF 4-13 h), `semantic` says `off` or `partial` meanwhile |
| `tokens` | a new agent token is minted | update each client's `X-A2kay-Token` (`docker exec a2kay a2kay token`); none in `A2KAY_AUTH=network` |
| `trust.yml` | every job is inert until trusted again | `docker exec a2kay a2kay admin trust_vault` |
| `history-status.json`, `audit.jsonl`, `runs.sqlite` | status and job run history start over; the audit log of past writes is gone (the commits keep their trailers) | none |

The deploy key is installed from `A2KAY_VAULT_SSH_KEY` at each start, so it is not lost.

**The config volume is lost, the vault is intact.** Start the container, wait for `a2kay health` to say `ready`,
then `docker exec a2kay a2kay token` and `docker exec a2kay a2kay admin trust_vault`. A job run before that is refused
with `trust_required` ("review the jobs, then run `a2kay admin trust_vault`") and the scheduler runs nothing; the log shows
`scheduled job ... failed to dispatch` until then. The vault is not touched: same files, same commit, `git status` clean.
Watch `search.coverage` in `a2kay health` (or `a2kay status`) for the embedding to return.

**The vault volume is lost, the remote is intact.** Start with an empty vault volume and `A2KAY_VAULT_REMOTE` set: it is
cloned, LFS objects included, never initialised. The indexes in the config volume catch up with the clone at start.

**An older copy of the vault is restored.** Stop the server first. Restore the whole folder, `.git` included, from the
backup, then start it. The start compares every file with the index: a file that went backwards is read back from disk, a file
that vanished leaves find and the graph, an entity newer in the index than in its file is replaced by the file's version. The
history sync then fast-forwards whatever the remote holds beyond the copy, so the newer work returns by itself. Work
written on the older copy while the remote moved on is a merge, or a conflict that locks the vault (`state: conflict`, verbs
refused with `vault_locked`) until you fix the files and run `a2kay sync`; nothing is ever force-pushed. If a restore tool
keeps both size and modified time of a changed file, the start trusts the stamp: run `docker exec a2kay a2kay admin reindex`
to read everything again.

**Only the embed cache is lost.** Nothing changes for the agent: the vectors are in the index. They are computed again
only at the next index rebuild. **The cache and the index are both lost:** find works lexically at once, `semantic` is `off`,
then `partial`, and the background pass embeds again (the numbers above). **Only the index is lost:** the vectors come back
from the cache with no model call (`search.coverage.pass` is `restoring`).

**A damaged derived file** (corrupt, or truncated by a full disk) is set aside as `<file>.corrupt-<time>` at the next start
or `admin reindex` and rebuilt; delete the `.corrupt-*` files once you have looked at them.

**Do not:**

- copy older files over a running server, or over a newer `.git` (files only): the start commits them as one new change,
  `recovered: uncommitted changes found at startup`, that reverts the newer edits. The history keeps them, and `git revert` of
  that commit brings them back, but the remote then holds the revert;
- force-push, or `git reset --hard` the vault against the remote, to "fix" a diverged vault: resolve the conflict and `a2kay sync`;
- delete the vault volume to fix an index problem: the indexes are the config volume's, and `admin reindex` rebuilds them;
- copy `embed-cache.sqlite` out of a running server without its `-wal` and `-shm` files.

## Running on a VPS

For a box with no GPU and no one watching. What `compose.yml` and the image already say, with the reasons.

**Readiness.** Measured on the Mac with the 131k-chunk vault: the port listens 6 to 15 s after start and the
server is ready 10 to 25 s after (a warm restart); a forced rebuild of the derived index takes about 5 min to
ready and then about 2 min restoring the cached vectors; the first index build took 260 s; a loaded Mac adds
about 85 s. Embedding without the cache costs hours, but it is background work: the server is ready, answers
lexically, and `/healthz` `search.coverage` says how far it got. Count a slow VPS CPU at three to four times
the Mac, plus the clone and a 1 GB model pull: 25 to 30 min to ready, from nothing, at worst.

**Healthcheck.** One check, readiness: `a2kay health` is 0 only on a 200. Its start period is 45 min (the
first success ends it, so a fast start is seen within 5 s), then 10 misses 30 s apart (about 5 min, 7 at the worst, each allowed 15 s),
make the container `unhealthy`. Docker itself never restarts an unhealthy container (`restart:
unless-stopped` acts on an exit; there is no `depends_on`), but a healer such as the homelab's autoheal does,
and a restart during a rebuild starts the rebuild over: a start period shorter than the real rebuild is a
loop that never finishes. The start period is the whole protection; a server that hangs in boot is therefore
noticed after 45 min, not sooner. For a monitor that wants liveness apart from readiness, `/healthz` is
answered by the process from its first second and its body carries `ready`, `stage` and `search.coverage`: any
JSON answer, 200 or 503, is alive; only silence is not. (While the index rebuilds, a2kay-6x01.54, a loaded
Mac has gone silent for up to 2 min: judge liveness over minutes.) A conflict lock after ready is a 503 too,
and a restart does not clear it (the lock is git's `MERGE_HEAD`): the owner fixes the files and runs `a2kay sync`
(ADR 0040), so an autoheal restart of a locked vault is a loop to avoid, not a repair.

**Memory.** Resident, measured on the devbox (8 cores) with the real models in one process, 2026-10-28: 0.1 GB
after the imports, 0.96 GB with the embedder loaded and 64 documents embedded, 1.56 GB with the small reranker
warm, 3.07 GB with the main one warm and scoring 30 pairs (bge, int8). The vault's part is computed, not
measured: the vectors (131k x 768 x 4 B = 0.4 GB, read by a scan, so page cache) and an index build's working
set bring the peak to about 4 GB. Re-measure on the real vault with `ps -o rss` on the Mac's server. `compose.yml` sets `mem_limit: 6g` and `memswap_limit: 6g` (no
swap): half as much again as the peak, and a box smaller than 8 GB is not for this server. At the limit the
kernel kills the process (exit 137, `docker inspect` shows `OOMKilled`; nothing is logged first), `restart:
unless-stopped` starts it again, and boot recovery commits what the kill left. The embed cache and the stores
survive, so a repeat costs the rebuild, not the embedding.

**CPU.** No `cpus:` is set. The embedder takes half the CPUs it may use (`n_threads` and `n_threads_batch`),
onnxruntime takes at most four intra-op threads and one inter-op, so a find and the background embedding share
the box. "May use" is the cgroup quota (`cpus:` of the overlay, `cpu.max`) when it is lower than the host's
cores: a count from `os.cpu_count()` alone would start eight threads on a 16-core host that grants two.
Reasonable: 4 vCPUs or more; 2 work, with a long first embed.

**Logs.** Stdout is the only log: compose caps it at 5 files of 20 MB (`json-file`). The audit log
(`audit.jsonl`) rotates at 5 MiB under the config home. Job run history (`runs.sqlite`) keeps the newest 1000
runs of each job, cut when the scheduler starts. The vault's git history is not pruned and a2kay never runs
`git gc` or `git lfs prune`: git's own auto-gc runs in the clone, and the LFS objects of every version of every
attachment stay in `/data/vault/.git/lfs` (ADR 0040, 0041). Watch the volume; pruning is the owner's act.

**Volumes to back up.** `vault` is a clone: its remote is the backup, provided the server has pushed (an
unpushed commit is the one thing the volume holds alone; `docker exec a2kay a2kay sync` first). In `config`,
keep the token and trust store (`a2kay token` is minted once; a new one means every client is reconfigured)
and `a2kay/<instance>/embed-cache.sqlite`, which is hours of CPU; the other indexes rebuild in minutes. `models`
is downloaded again, never backed up.

**The deploy key as a secret.** `A2KAY_VAULT_SSH_KEY` is visible in `docker inspect`. Give the key as a file
instead, in the deploy's overlay, and leave the variable out (both is refused):

```yaml
services:
  a2kay:
    environment:
      A2KAY_VAULT_SSH_KEY_FILE: /run/secrets/vault_ssh_key
    secrets: [vault_ssh_key]
secrets:
  vault_ssh_key:
    file: ./secrets/vault_ssh_key   # on the host: owned by uid 1000, mode 0400
```

The server reads it at start, writes its own 0600 copy under the config home for ssh, and refuses an unreadable
or empty file with the path. Compose ignores `uid` and `mode` for a file secret outside swarm, so the host file
itself must be readable by uid 1000.

**Upgrade and rollback.** An image upgrade is a deploy of a newer tag; the volumes carry over. When the new
a2kay reads a newer vault format the server refuses to start and says `run a2kay migrate`. Migrations are
one way: an older image refuses a vault in a newer format, so rolling the image back after a migration needs
the vault back as it was. The order:

1. Before the upgrade, with the old server still up: `docker exec a2kay a2kay sync`. `migrate` refuses a
   vault with uncommitted changes, because it wants a commit to go back to.
2. Deploy the new image; it refuses the old vault with the reason in `docker logs` and exits, and `restart`
   keeps trying until the vault is migrated.
3. Migrate in a one-off container of the new image on the same volumes, the server stopped:
   `a2kay migrate`. When the format changes it first tags `HEAD` as `a2kay/pre-migrate-format-<old>-<utc>` and
   says so. An interrupted run is finished by running it again with `--allow-dirty` (the stamp is written
   last, so the vault still reads as needing it).
4. Roll back: deploy the older image and `git reset --hard <tag>` in the volume's clone, before the server
   syncs. Once the migrated state has been pushed, the remote has to go back to the tag's commit too: from a
   laptop with write access, `git push --force <remote> <tag-commit>:<branch>`, with a2kay stopped (a deliberate rollback, the one force-push the Backup section's "do not" does not mean). The tag is
   local to the volume, so read its commit (`git -C /data/vault rev-parse <tag>`) before any volume is lost.

**What the homelab owns.** The placement's `health_timeout_seconds` and `deploy_timeout_seconds` must outlast a
first start (a warm one is under 30 s, a first one up to the 45 min above); autoheal must not be pointed at a
container before its start period is over; the key as a secret file; the volumes' backup class.

## Boundaries (v1)

- **Local only.** The token + loopback bind + host/origin protection is the same same-uid
  boundary the old UDS had. Real remote exposure (TLS / tailnet, hosted clients) is the T1
  remote-mode follow-on (see `serve-owner-bridge` deferred tasks). The container (above) is the
  exception: a private network and the login in front of it are its boundary.
- **You start it explicitly, but it can stay up on its own.** No auto-spawn from a session — an
  unsupervised orphan is exactly what this model avoids. Launching (or quitting) the menu-bar app
  is the explicit start/stop; opt into OS auto-start with **Start at login** / `a2kay
  owner-login-item install` (§5). Once installed, launchd keeps the supervisor alive and the
  supervisor keeps the serve child alive.
- **Version skew is git-sha level.** Uncommitted working-tree edits to a running server are not
  detected; restart the server after changing its code.
