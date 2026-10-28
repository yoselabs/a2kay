# Running one a2kay server for many sessions

a2kay owns its derived state (five DuckDB sidecars) with a **single-writer** lock. If every
Claude Code session launches its own a2kay subprocess, the second one to open the DuckDBs is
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

This process owns the DuckDB sidecars, the file watcher, and the job scheduler for its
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

`A2KAY_SWITCH_INTERVAL` is an experiment knob for a loop that starves while a worker thread runs (macOS): the seconds
CPython lets a thread hold the GIL before handing it on, read once at start. Unset leaves CPython's default (0.005);
try `0.001` or `0.0005` with a restart. A value that is not a number from 0.0001 to 0.1 is logged as a warning and the
default stays. The start log says the interval in effect (`gil switch interval ...`).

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
model pull, index) has 15 minutes before a failing check counts.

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
