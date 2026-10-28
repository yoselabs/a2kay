# Working model — how people use a2kay day to day, built from patterns they already know

> **Decided in ADR 0046** (`docs/adr/0046-knowledge-folder-and-repo-vaults.md`). This file is the design record behind it; where they differ, the ADR wins.

> **Amended 2026-10-28 (ADR 0046 section 3, owner):** Drop goes away. Its jobs split into Knowledge (the vault, through MCP), Import (the hand-over queue) and a workspace per project, `~/Workspaces/<project>` for every project, code or not (a plain folder the project entity names, not an entity kind; outside the vault's history and index). Desks, `Scratch/` and the "desk" folder below are superseded by that workspace; `Knowledge/` holds only `Vault/` and `Import/`.

2026-10-05. Status: **draft for the owner's decision.** Revised the same day: repo vaults per ADR 0042; §6 supersedes desk work files inside the vault. Companion to `user-journeys.md` (the
journeys and gaps). This doc picks, for each question a user faces, the pattern most people
already know from another tool, so nobody has to learn a new way of working.

Research base (one pass each, sources inline): note tools (Obsidian, Notion, Logseq, Apple Notes,
Evernote, DEVONthink, PARA/GTD/Zettelkasten), AI memory products (Hindsight, mem0, Letta, Zep,
Basic Memory, Claude Projects, Claude Code memory, ChatGPT Projects, NotebookLM, Cursor, Cline),
team wiki and repo-docs practice, and drop-folder ingestion (Paperless-ngx, DEVONthink, Calibre,
PhotoPrism, Immich, Syncthing, iCloud/Drive sync). Claims marked *inferred* were not confirmed
from a primary source.

## 1. The questions, and the pattern each borrows

| Question | Familiar pattern | a2kay today | Pick | Without it |
|---|---|---|---|---|
| Who edits the knowledge files? | Basic Memory: humans edit the folder in Obsidian/VS Code; the agent writes only through tools (`write_note`, `edit_note`) [1]. Obsidian MCP: same [2]. | Same rule; only `Write`/`Edit` tools are denied on the vault. | Keep. Enforce for agents with a Bash hook too (P3 in `user-journeys.md`). Humans keep Obsidian. | Agents bypass validation and history with `sed`/`cp`. |
| What does the drop folder do with a file? | **Queue:** Paperless-ngx removes consumed files; failures stay with an error in the app [3]. DEVONthink's Finder Inbox moves files in [4]. Calibre auto-add deletes after copy [5]. The file leaving *is* the receipt. **Index** (Immich, Syncthing receive-only) never touches files [6] — and is never named "Inbox". | Behaves as an index, named as a queue. No receipt. | Queue mode: on success move to `Inbox/Processed/YYYY-MM/`; on failure move to `Inbox/Failed/` with `<name>.error.txt`; a duplicate is linked to the existing item, then moved to Processed. Move, never delete. | Users re-upload, see nothing change, stop trusting it; storage doubles. |
| Where does a knowledge-only session open? | Obsidian / Basic Memory: open your vault folder [1][7]. | `~/Documents/Drop`, parent of the inbox. | `Knowledge/` (§2). | — |
| Where does scratch go? | No product names an agent scratch area. Practice: Claude Code session scratchpad; gitignored `scratch/`, `.scratch/`, `.git/info/exclude` [8]. Rule everywhere: scratch is never the only copy and never feeds a knowledge store automatically. | Wherever the session opened. | In a desk's work folder, `desks/<date>-<topic>/work/` inside the vault, gitignored; the agent creates the desk itself (§2). | Scratch lands in client repos or next to the inbox. |
| Which vault does a session talk to? | Endpoint fixes the scope: Hindsight `/mcp/{bank}`, Basic Memory `--project`, Graphiti `--group-id`; vendors recommend tools that carry no scope [9]. | Same: one instance per vault, one token each. | Keep. A second vault = a second MCP entry. | — |
| Repo knowledge vs personal knowledge | Claude Code layers: user `~/.claude/CLAUDE.md` (personal, all projects), project `./CLAUDE.md` (committed, team), local `CLAUDE.local.md` (personal, one repo, gitignored) [10]. Confluence personal space → Move to team space [11]; Notion Private → Teamspace [12]. Docs-as-code: ADRs and `docs/` reviewed in PRs [13]. Atlassian and Notion agent integrations: the knowledge base holds spec, decisions and status; the repo holds code [22][23]. | No rule. Repo vaults planned: ADR 0042 (first outside audience = coding teams), bead `a2kay-dqn` (repo mode, no auto-commit, many sessions per vault). | Personal vault = the user layer. A **repo vault** = the project layer: plain markdown inside the repo, committed and reviewed through the repo's own git and PRs, readable without a2kay. Tie-break: **if it stays true and useful to a teammate after you leave, it goes to the repo vault**; otherwise the personal vault, which keeps your own lesson and a link, not a copy. | Team facts hoarded in a personal vault; copies drift. |
| Client confidentiality | Consultants: one unit per client you can hand over or delete — a separate vault/workspace or a top-level folder per client [14]. Employer owns notes that refer *exclusively* to its work (NSPE) [15]; keep the transferable lesson, not the implementation [16]. | Project entities exist; nothing marks client material. | One vault, one project per client, everything client-specific linked to it so it exports or deletes as a unit. A separate instance only when a contract requires return or destruction. | "Purge everything about client X" cannot be answered. |
| Files from phone / web (remote) | Claude Projects, NotebookLM: upload in chat [17][18]. Basic Memory cloud, Khoj: a synced folder pushed to the server [1][19]. Getting a file back: download. | Widget planned, not built; inbox only if synced to the server host. | Upload widget (≤10 MB) for chat; the synced Inbox for larger files; `intro` states which routes this deployment has (P7). Produced files come back as a download link. | Originals lost behind summaries; no way out. |
| Names | Container: **vault** (file tools), **workspace** (cloud). Inbox: **Inbox**. Attachments: `attachments/`. Archive: **Archive** [7]. | vault, Drop/Inbox. | Keep `vault` (glossary canon, and the Obsidian word). User-facing copy for non-technical users may say "Library". `Inbox` only for the queue folder. `desks/` for working areas. | — |

Rejected: a memory-only API (Hindsight `retain`/`recall`, mem0, Zep). Simplest for a phone user,
but it has no human-editable files, which is what a2kay is.

## 2. Desks inside the knowledge base

Owner, 2026-10-05: sessions should not need a hand-made folder each time, and the working areas
("desks") should be organised inside the knowledge base, like the per-session workspaces used for
repositories. In this repo the desktop app creates one git worktree per session under
`.claude/worktrees/`: inside the repo folder, made by the tool, left out of history, merged back
on purpose. A desk copies that mechanism.

What other systems do (one research pass):

| Claim | Verdict | Who already does it |
|---|---|---|
| Working areas live inside the knowledge base | supported | Claudesidian `01_Projects/<x>/`, archived with its outputs [24]; GBrain `projects/<slug>.md` status page, idea → project → `archive/` [25]; Notion private page or `creation_mode: draft`, moved later [23]; Confluence unpublished draft [22]; Copilot Notebooks [26] |
| Working files belong in curated history | refuted | GBrain keeps bulk material in a `db_only` tier its sync adds to `.gitignore`, and transcripts in `~/.gbrain` [27]; OpenClaw and Hermes keep sessions in a database outside the workspace [28]; Letta works in git worktrees [29]; Claude Code gives each session a scratchpad outside the repo |
| A desk as a typed entity owning its working folder, with a promotion step | untested | no system found doing it; Claudesidian project folders and GBrain project pages each have half. One pass, not a market scan |
| Finished work is filed back on purpose | supported | Karpathy LLM Wiki: "good answers can be filed back into the wiki" [30]; `fivetaku/llm-wiki` inbox → compile → wiki, folder position is status [31] |

### The design

- **Desk is a kind** (ADR 0026: everything is a node). Its page is curated and committed: goal,
  status (`open` / `done` / `archived`), link to the project it serves, a dated log, links to what
  it produced.
- **Its work folder is a non-curated tier inside the vault:** `desks/<date>-<topic>/work/`,
  gitignored, written freely by the agent with ordinary shell commands. Visible name, not a
  dot-folder, so Obsidian and Finder show it.
- **The agent makes desks, never the user.** First time a session needs scratch, it creates a desk
  through MCP; a later session on the same topic finds the open desk with `find` and continues.
- **Closing a desk = promotion.** Outputs become entities, files worth keeping become attachments
  (through the normal ingress, so they get history and validation), the desk goes `done`. The work
  folder is not backed up by git; nothing in it may be the only copy of something that matters.
- **Sessions open in `Knowledge/`.** The earlier A/B fork is gone: the vault is where you open,
  and the hook (P3 in `user-journeys.md`) becomes an allowlist — shell writes are refused
  everywhere in the vault except `desks/*/work/`.
- **Remote:** the desk entity lives on the server; the work files stay in the session's local
  scratch, because a remote server does not host the agent's shell. Promotion goes through the
  attachment ingress.
- `Drop/kay-assess` and `Drop/npd` become the first two desks.

### What has to change for it

Three subsystems treat the whole vault folder as curated. Each needs a carve-out for
`desks/*/work/`, or transcripts and scripts get committed within a day:

| Subsystem | Today | Change |
|---|---|---|
| watcher | commits a hand edit as an external edit, principal `fs` | ignore `desks/*/work/` |
| workspace sweep | commits every other file daily | skip `desks/*/work/` (gitignore covers it) |
| vault remediation / validation | reports stray non-entity files | treat `desks/*/work/` as expected |

### Rejected

- **Desk outside the vault (`~/Documents/Desk/`).** Works, but splits one piece of work across two
  places and leaves desks invisible to search, links and the web UI.
- **Desk work files in git (or LFS).** Every system checked keeps them out; LFS is git history by
  another door.
- **A shared multi-space server (Notion-style "spaces" chosen per call).** Repo vaults (ADR 0042,
  `a2kay-dqn`) already give teams a shared vault without a second scope mechanism.

## 3. Where you work, per deployment

Owner, 2026-10-05: locally, people `cd` into the knowledge folder (or a subfolder) and work there,
maybe with the folder in iCloud so other devices follow. On a server there is no such folder —
which folder does a session open then?

### What other systems prescribe (one research pass)

| Option | Who prescribes it | Where you work | Files and scratch | Breaks when |
|---|---|---|---|---|
| **Open the knowledge folder** | Karpathy LLM Wiki ("Obsidian is the IDE… the wiki is the codebase") [30]; Basic Memory local projects [1]; Claudesidian [24] | the folder itself | scratch in an ignored subfolder; files dropped in | the knowledge lives on another machine |
| **Thin client: MCP only, no local copy** | GBrain `gbrain connect <url> --install`, writes only through MCP; no local clone in its remote guide [32] | whatever folder the session opened | scratch local and unrelated to the knowledge; files go up as MCP payloads (GBrain: 8 MB per call) | you want to browse in Obsidian, or hand over a large file |
| **Folder bound to the remote, kept in sync** | Basic Memory Cloud `project add --cloud --local-path`, push/pull/bisync with conflict flags [33]; Obsidian Headless [34] | a local mirror | ignored subfolder; drop then sync | two copies, conflicts, stale reads between syncs |
| **Agent lives on the server** | OpenClaw gateway (workspace on the server; phone and Mac are "nodes") [28][35]; Hermes [28]; Claude Code over SSH or Remote Control [36] | on the server; the human talks through chat or a phone | scratch on the server; files arrive as chat attachments | your laptop repos and files are not there |
| **Git clone on every machine** | LLM Wiki ("just a git repo"); OpenClaw's prescribed local copy of the workspace [35] | your clone | gitignored folders; commit and push | phone and claude.ai have no clone |

None of them prescribes a laptop working folder for the remote case; GBrain stops at MCP only,
Basic Memory and OpenClaw offer a bound local folder as an opt-in.

### iCloud for the vault folder

| Setup | Verdict | Why |
|---|---|---|
| vault with `.git` inside iCloud / Dropbox / OneDrive / Drive, server writing | **unsafe** | git's own FAQ: "do not use a cloud syncing service to sync any portion of a Git repository" — missing objects, broken refs [37]. a2kay commits every write |
| two machines writing one synced folder (two servers, or server + Obsidian elsewhere) | unsafe with git, risky without | iCloud has no locking; last writer wins, `Note 2.md` copies [38] |
| markdown in iCloud, no git, Obsidian only | safe enough | Obsidian supports it on Mac/iOS; turn off "Optimize Mac Storage" or mark Keep Downloaded [38] |
| each Mac keeps its own clone outside iCloud, git syncs through the remote | **safe** | git FAQ's recommendation; a2kay's sync (ADR 0040) already merges the remote every ~10 min |
| derived indexes (SQLite/DuckDB) in a synced folder | unsafe | a per-file syncer separates the database from its `-wal` file [39]; a2kay keeps them outside the vault already |

Evicted iCloud files become placeholders ("dataless" since Sonoma); reading one triggers a
download, so a full re-index would pull the whole vault [40]. The owner's `~/Documents` appears
not to be iCloud-synced today (no File Provider attribute on the folder; checked 2026-10-05).

**Verdict on "vault in iCloud, `cd` into it from any Mac": refuted as stated** for an a2kay vault.
What survives: "my knowledge on every Mac" — through a clone per Mac (git is the sync), or
through one server every Mac reaches over MCP. iCloud stays right for the **inbox**: files only
flow in, and the server moves them, never commits them in place.

### The design: one shape of working folder in every mode

Every session opens a **knowledge folder**: `.mcp.json` pointing at the server, a `CLAUDE.md`
with the routing rules, `desks/`, and `Inbox/`. What differs is what else is in it.

| Mode | The knowledge folder is | Desk work files | Inbox |
|---|---|---|---|
| **Local** (server on this Mac) | the vault itself, `~/Documents/Knowledge` | `desks/<desk>/work/` inside the vault, gitignored | the synced inbox the server sweeps |
| **Server, laptop attached** | a folder `a2kay connect <url>` creates (`~/Knowledge` by default): no copy of the vault, only `.mcp.json`, `CLAUDE.md`, `desks/`, `Inbox/` — like `gbrain connect` and `vercel link` | `desks/<desk>/work/` in that folder; the desk *entity* is on the server | the bridge (`a2kay bridge`, already relays MCP to the server) uploads what lands here |
| **Several Macs, one owner** | each Mac: a clone + its own server (supported today), or `a2kay connect` to one server | per Mac | per Mac, or one synced inbox |
| **Phone / claude.ai** | none | none; desks still exist as entities | upload widget, or the synced inbox |
| **Agent on the server** (OpenClaw-style, Claude Code over SSH) | the vault on the server, as Local | on the server | as Local |
| **Coding repo** | the repo; personal vault attached; repo vault if the repo has one | the repo's own scratch (session scratchpad, gitignored) | personal inbox |

The desk entity is always in the knowledge base; only its work files follow the machine the agent
runs on. A session never has to make a folder: the knowledge folder is made once (by install or
`a2kay connect`), desks are made by the agent.

## 4. Recommendation

- Desks as above.
- Inbox becomes a queue. Spec change to `attachment-inbox`: "SHALL NOT delete or move" narrows to
  "SHALL NOT remove from the synced folder". **Test first:** on macOS, iCloud and Drive for desktop
  use File Provider, where a move changes only the parent folder [20] (*inferred* to sync as a
  move); Drive on Windows and mirror mode are unverified; moving a file mid-sync is a known source
  of `x 2.pdf` conflict copies [21]. Guard: move only after the settle interval and the commit,
  pick a free target name before moving, skip `.icloud` placeholders and zero-byte stubs. Use
  visible folder names (`Processed`, `Failed`); iOS Files hides dot-folders.
- Repo knowledge goes to a repo vault (the project layer); the personal vault is the user layer.
- One personal vault, project per client; separate instance only by contract.
- One shape of knowledge folder in every mode (§3): the vault locally, an `a2kay connect` folder
  against a server. The vault itself never goes in iCloud; at start the server refuses a vault or
  derived-data path under `~/Library/Mobile Documents`, `~/Library/CloudStorage` or `~/Dropbox`.
  Multi-Mac goes through git or one server.

## 5. Open for the owner

Superseded by §7.

## 6. Round 2 — owner feedback, 2026-10-05

Owner: agents reach the knowledge **only through MCP — no direct reads, no direct writes —
strictly**, set up with `AGENTS.md`/`CLAUDE.md` and hooks. iCloud support is important (local users
want the simple way), not critical. Remote must work from claude.ai / ChatGPT with no CLI. The
"local folder linked to the server, like Dropbox" is wanted, later. `a2kay connect <url>` needs more
thought.

### Strict MCP-only changes where the session opens

What Claude Code can enforce (official docs, checked 2026-10-05) [41][42]:

- `Read`/`Edit` deny rules cover the file tools, Grep and Glob, and the shell commands Claude Code
  recognises (`cat`, `grep`, `sed`, redirects) — not arbitrary scripts.
- The sandbox enforces filesystem limits on every shell command at OS level. Exact setting names to
  confirm when built.
- **An allow rule cannot carve an exception out of a deny rule**, and `!` negation cannot reopen a
  file inside a directory denied as a whole.

So "deny the vault, except `desks/*/work/`" is not enforceable with settings — it would need custom
hook code parsing shell commands, which is the weak spot. The clean rule is: **the whole vault
path is denied, no exceptions.** That means the folder a session opens cannot be the vault.

**Revised: the knowledge folder and the vault are always two folders, in every mode.**

| | Knowledge folder (you open it) | Vault (server storage) |
|---|---|---|
| Holds | `AGENTS.md`, `CLAUDE.md` (imports `AGENTS.md`), `.claude/settings.json` denying the vault path, `.mcp.json`, `desks/<desk>/` work files, `Inbox/` | entities, attachments, history |
| Agent may | read and write freely | nothing directly; MCP only |
| Local | e.g. `~/Documents/Knowledge` | anywhere the server is configured (`~/Documents/Knowledge Base`, an iCloud folder in synced mode, …); Obsidian may still open it |
| Remote | same folder, `.mcp.json` points at the server's address | on the server |

Desk *entities* (goal, status, log, outputs) stay in the vault; desk *work files* live in the
knowledge folder. This supersedes §2's `desks/*/work/` inside the vault and §3's "Local: the
knowledge folder is the vault". The watcher, workspace-sweep and remediation carve-outs in §2 are
no longer needed.

Codex and other agents read `AGENTS.md` but have their own sandbox settings; equivalents not checked.

### `a2kay connect <url>` → `a2kay init`

The URL was the server's address when it runs elsewhere (`https://kb.example.com/mcp/`). Draft
replacement, to brainstorm: `a2kay init` turns the current folder into a knowledge folder — writes
`AGENTS.md`, `CLAUDE.md`, the deny settings, `.mcp.json`, `desks/`, `Inbox/`. Locally it finds the
running instance by itself; the address is asked only for a remote server. The installer or the
menu-bar app runs it once for the default folder, so most people never type it.

### Web-only (claude.ai, ChatGPT): scratch and big files

| Need | How | Status |
|---|---|---|
| scratch | the chat's own code sandbox; it cannot reach the a2kay server | as the client provides it |
| desk | the desk entity on the server; the chat writes notes and outputs into it through MCP | design above |
| files ≤10 MB | upload widget (MCP Apps). ChatGPT: custom apps only in developer mode (ADR 0042) | planned, not validated |
| large files | a tool returns a one-time upload link; the person opens it in the browser and uploads to the a2kay web app (ADR 0042 §8) | new idea, untested |
| large files, later | the synced knowledge folder ("like Dropbox"): drop a file, the server takes it | wanted, later |
| files back out | download link | P10 in `user-journeys.md` |

### iCloud: a second storage mode, not a ban

§3 refuted "vault with `.git` inside iCloud". That stands. What the owner wants is a mode where
iCloud *is* the sync, with no git in the folder. Draft, to brainstorm:

| Concern | Git mode (today) | Synced-folder mode (iCloud, Dropbox, Drive) |
|---|---|---|
| Sync between devices | push / pull / merge (ADR 0040) | the cloud service |
| History | commits in the vault's repo | none in the synced folder; optionally a local-only history kept by the server outside it |
| Conflict | merge conflict locks the vault until fixed | the service writes a copy (`Note 2.md`); the watcher detects it and reports a conflict to resolve through MCP |
| Writers | one server per clone | must stay one writing server (iCloud has no locking); other devices read, or open it in Obsidian |
| Evicted files | n/a | require "Keep Downloaded"; detect placeholder files and refuse to index them as empty |
| Phone | through the server | Obsidian on iPhone reads the same folder |

## 7. Open (superseded by §8)

1. Strict rule → knowledge folder separate from the vault in every mode (above). Confirm.
2. `a2kay init` shape (above) — brainstorm.
3. Synced-folder storage mode — design work, after 1–2.

## 8. Round 3 — the vault as a subfolder of the knowledge folder, 2026-10-05

Owner: open the knowledge folder itself; inside it, one subfolder is the knowledge base's internal
state, another is the drop folder. Mixed feelings about desks: they clash with the `project`
kind, with repository workspaces, and with the fact that a chat often starts before anyone knows
which project — new, existing, or none — the work belongs to.

**This satisfies the strict rule.** The deny rule covers one subfolder path; nothing needs an
exception. §6's "two separate folders" is replaced by this layout:

```
Knowledge/                      the folder you open; agents read and write freely
  AGENTS.md, CLAUDE.md          routing rules; CLAUDE.md imports AGENTS.md
  .claude/settings.json         denies Read/Edit on Vault/** ; sandbox does the same for shell
  .mcp.json                     the a2kay server (local instance, or a remote address)
  Vault/                        server-owned; MCP only. Obsidian may open it
  Inbox/                        drop files here; the server takes them (Processed/, Failed/)
  Scratch/2026-10-05-<topic>/   agent work files, one folder per piece of work
```

Remote: the same layout without `Vault/` (it is on the server); `a2kay init` creates it.

**Desks are dropped as an entity kind.** Scratch is a dated folder the agent creates, named by
date first because the topic and project may be unknown at the start. Knowledge is filed when an
output is promoted: the agent creates the entity and links it to a project — existing, new, or
none — at that moment, not when the session starts. If the session's own record is worth keeping,
it goes into the day's `journal` entry (kind exists; one entry per date, appended). Familiar from:
Claude Code's session scratchpad, OpenClaw `memory/YYYY-MM-DD.md`, Logseq journals.

**Placement rule with iCloud:** if `Knowledge/` sits in iCloud, `Vault/` must run in synced-folder
mode (no `.git` inside, §6), because git inside a synced folder is unsafe (§3).

### Conflict handling is per sync mechanism

Each storage mode brings its own conflict detector; the engine turns every kind of conflict into
one thing: a conflict on an entity, reported through MCP and resolved there.

| Mechanism | What a conflict looks like | Detection |
|---|---|---|
| git (today) | merge conflict markers; vault locked (ADR 0040) | git merge state |
| iCloud | a second file, `Note 2.md` | sibling file carrying the same entity id |
| Dropbox | `Note (conflicted copy <device> <date>).md` | name pattern + same id |
| Google Drive | `Note (1).md` | name pattern + same id |
| Syncthing | `Note.sync-conflict-<date>-<device>.md` | name pattern + same id |

Resolution, draft: the server's index holds the last version it saw of each entity, which serves
as the common ancestor. If the two copies changed different fields or different parts of the
body, merge automatically and remove the copy; otherwise keep both, mark the entity conflicted,
and ask through MCP which wins. Untested; needs a design pass before any build.

### Open

1. Name of the internal subfolder: `Vault` (the glossary's word, Obsidian's word) or `Library`
   (Apple Photos / DEVONthink sense: managed by the app, don't edit by hand). Owner floated
   "core" / "content".
2. `Scratch/` lifetime: kept until deleted by hand, or pruned after N days once nothing links to it.

## 9. Round 4 — name, git boundary, setup on another computer, 2026-10-05

Owner: the internal folder is **`Vault/`**. Detect iCloud / Dropbox / Syncthing and switch mode
automatically; maybe one config file says how the folder works. Open: is the git repository
`Vault/` or the whole knowledge folder? Do `settings.json` and `AGENTS.md` go into git? How does a
second computer get set up?

### Where the git repository ends

| | **R1: `Vault/` is the repository** | R2: `Knowledge/` is the repository, `Vault/` a subfolder |
|---|---|---|
| In git | only knowledge: entities, attachments, `.a2kay/` (ontology, jobs) | also `AGENTS.md`, `CLAUDE.md`, `.claude/settings.json`, `.mcp.json`; `Inbox/`, `Scratch/` gitignored |
| Generated files | rewritten by `a2kay init` on each machine, so an a2kay upgrade updates them everywhere | versioned copies drift from the templates of newer a2kay versions; machine-specific values (`.mcp.json` address) get committed |
| Who commits | the server, as today (ADR 0040) | the server, plus someone for the non-vault files |
| Same shape as a code repo with a repo vault | yes: the code repo plays the knowledge-folder role, the repo vault is the subfolder (repo mode, no auto-commit, `a2kay-dqn`) | only by coincidence |
| Today's vault | already this: `~/Documents/Knowledge` holds `.git`, `.a2kay/`, `.obsidian/` | needs a restructure |

**Recommended: R1.** The knowledge folder around `Vault/` is per machine and regenerated; user
additions to `AGENTS.md`/`CLAUDE.md` survive because a2kay writes only inside a managed region
(the `managed-region` spec already exists).

### Setting up another computer

One command, idempotent: creates what is missing, never overwrites a person's edits.

| Storage | Command | What it does |
|---|---|---|
| git | `a2kay init ~/Knowledge --from <git remote of the vault>` | makes the folder, clones the vault into `Vault/`, writes `AGENTS.md`/`CLAUDE.md`/settings/`.mcp.json`, installs the login item, asks once to trust the vault's jobs (trust is keyed to the vault path) |
| iCloud / Dropbox / Syncthing | `a2kay init ~/Library/Mobile Documents/…/Knowledge` | the folder is already there via sync; detects the mode, writes the per-machine files, registers the server. **Open:** only one machine may write `Vault/` at a time; the second is a reader, or runs no server and connects to the first |
| remote server | `a2kay init ~/Knowledge --server <address>` | no `Vault/`; writes the rest pointing at the server |
| web only | nothing | add the connector in claude.ai / ChatGPT |

### Detecting the sync service

| Service | Signal (to verify per OS) |
|---|---|
| iCloud Drive | path under `~/Library/Mobile Documents/`; or `~/Documents`/`~/Desktop` with "Desktop & Documents" on (File Provider attribute on the folder) |
| Dropbox, Google Drive, OneDrive | path under `~/Library/CloudStorage/<Service>-…` (macOS File Provider); `~/Dropbox` for the older client |
| Syncthing | a `.stfolder` marker in the folder or a parent |
| none | git mode |

Git mode inside any synced folder is refused, not silently allowed (§3). The detected mode is
written into the folder's config so a later move does not change it unnoticed.

### One config file for the folder

ADR 0035 already settled a typed config file per instance (TOML, chosen over YAML to avoid YAML's
implicit type coercion) in the OS config directory. What is new is a small file **in** the
knowledge folder, e.g. `Knowledge/a2kay.toml`: storage mode, vault path, server address, inbox
path. It travels with the folder through iCloud; per-machine secrets and ports stay in the ADR 0035
file.

### Naming clash to settle

The vault already has an `Inbox/` folder for adopted `inbox_file` entities. A drop folder named
`Knowledge/Inbox/` next to `Knowledge/Vault/Inbox/` is two inboxes. Options: rename one, or let the
drop folder be the only one people see (the vault's is MCP-only anyway).

## 10. Round 5 — decisions, sources, Rico, 2026-10-05

**Decided (owner):**
- **R1: `Vault/` is the repository.** The knowledge folder around it is per machine, regenerated
  by `a2kay init`.
- **The menu-bar app shows the storage mode**: git, iCloud, Dropbox, Syncthing.
- **Scratch may be lost** for now, like Claude Code sessions, which are not kept either.
  Retaining scratch is a later question.

**The drop folder is secondary.** Owner: most people drag a file into the chat window; the folder
name must be intuitive in English, Russian, Spanish and Turkish. Proposal: `a2kay init` names the
folder in the system language (Inbox / Входящие / Bandeja de entrada / Gelen Kutusu); the server
finds it through `a2kay.toml`, never by name, so renaming it is safe.

### Sources: the drop folder and Rico's `Calls/` are two cases of one thing

Rico (the owner's recorder) writes `~/Documents/Calls/<date>/<time>.{md,json}` plus two `.wav`
files per call: 159 days, 447 transcripts, 1,210 WAVs, 71 GB (measured 2026-10-05). The vault has a
`Calls/` area, mostly empty.

The drop-folder research found two families (§1): **queue** folders (Paperless, DEVONthink — the
file leaves when taken) and **index** folders (Immich external library, Syncthing receive-only —
the files belong to someone else and are never touched). Rico's folder is the second kind.

| | Drop folder | Library folder (Rico's `Calls/`, a scanner's output, Screenshots) |
|---|---|---|
| Owned by | the person, as a hand-over point | another app |
| a2kay does to the file | takes it, moves it to `Processed/` or `Failed/` | never touches it |
| Creates | an `inbox_file`, linked later | an entity per item through an **importer** (ADR 0042: "jobs that create or update entities of the pack's kinds from an outside source"), e.g. one `call` per recording, updated when the transcript changes |
| Declared in | `a2kay.toml` | `a2kay.toml`, naming the importer |

Both are a `[[sources]]` entry with a mode: `drop` or `library`.

**Open: copy in or point at.** ADR 0042 lists this undecided for outside systems. For Rico:
transcripts (text, small) copied into the vault as the call's body; audio either copied as
attachments (71 GB into git LFS) or kept in Rico's folder and referenced by path (vault no longer
self-contained; a reference breaks if Rico's folder moves or is pruned).


## 11. Round 6 — no scratch folder, one name for the drop folder, 2026-10-06

**Decided (owner):**
- **No `Scratch/` folder.** Working notes go into the knowledge base straight away: into a project
  when the project is known, otherwise into the day's `journal` entry, linked or moved once the
  project is clear. Throwaway files that are not notes (a helper script, audio chunks) use the
  agent session's own temporary folder, which a2kay does not manage.
- **One fixed English name for the drop folder**, the same for everyone; it must say what the
  folder is for.
- **Rico gets an importer** later (library-mode source, §10).

### The drop folder name

What the queue-style systems call it (§1 research): DEVONthink "Inbox" / "Global Inbox",
Paperless-ngx "consume", Calibre "auto-add", Evernote "Import Folders", PhotoPrism "import",
GBrain `inbox/`, Claudesidian `00_Inbox/`.

| Name | Says what happens | Problems |
|---|---|---|
| **`Import`** | files put here get imported | none found; the same word is used in software in Russian (импорт), Spanish (importar), Turkish (import / içe aktar) |
| `Inbox` | a place things arrive | reads as mail; the vault already has an `Inbox/` for adopted files — two inboxes |
| `Drop` | a place to drop things | says nothing about what happens next; the session-history problem this started from |
| `consume`, `auto-add` | — | jargon from one tool each |

**Recommended: `Import/`**, with `Import/Imported/` and `Import/Failed/` for the queue behaviour (§1).

### Layout now

```
Knowledge/
  AGENTS.md, CLAUDE.md, .claude/settings.json, .mcp.json, a2kay.toml
  Vault/      the git repository; MCP only
  Import/     put files here; taken files move to Import/Imported/, failures to Import/Failed/
```

## 12. Round 7 — `Import/` confirmed; config travels with the vault, 2026-10-06

**Decided (owner):** the drop folder is `Import/`.

**Correction to §9–§11:** `a2kay.toml` at the knowledge-folder root was wrong. How a vault
stores and syncs is a property of the vault — a git vault uses git on every machine — so it is
written in the vault and travels with it.

| Setting | Lives in | Travels by |
|---|---|---|
| storage mode (git / iCloud / Dropbox / Syncthing), conflict handling, which importers run | `Vault/.a2kay/config.toml`, next to the ontology and jobs already in `.a2kay/` | git commit in git mode; the sync service in the others |
| this machine's paths (where Rico writes calls, the `Import/` location if moved), server port, token | the per-machine config of ADR 0035 (OS config directory; secrets in env) | not shared |

Detection (§9) runs only when a vault is created. Afterwards the vault's own setting wins, and a
mismatch is an error: a git-mode vault found inside an iCloud folder refuses to start and says why.

Layout:

```
Knowledge/
  AGENTS.md, CLAUDE.md, .claude/settings.json, .mcp.json   generated per machine by a2kay init
  Vault/                                                    the repository; MCP only
    .a2kay/config.toml                                      storage mode and vault-wide settings
  Import/                                                   put files here
```

## 13. Round 8 — where the MCP-only enforcement lives, 2026-10-06

Owner: if config travels with the vault, shouldn't the hooks go into the vault repository too?

The rule travels with the vault; the enforcement files cannot.

| Piece | Lives in | Why |
|---|---|---|
| **The rule** — "agents reach this vault through MCP only" | `Vault/.a2kay/config.toml`, committed | a property of the vault, like its storage mode |
| **Enforcement for sessions opened in the knowledge folder** — deny rules, sandbox limits, hook | `Knowledge/.claude/settings.json`, written by `a2kay init` from the rule | Claude Code reads project settings from the folder a session opens, not from a subfolder like `Vault/` (to confirm against the docs when built); the vault's absolute path differs per machine |
| **Enforcement for sessions opened anywhere else** — a code repo with the personal vault attached | the user-level `~/.claude/settings.json`, written by `a2kay init` | a session in `~/Workspaces/foo` never loads `Knowledge/.claude/`; the user-level file covers every session. The owner's setup already denies `Write`/`Edit` there |
| **Repo vault in a code repo** | the code repo's own `.claude/settings.json`, committed by the team | path is relative to the repo (`knowledge/**`), so it is the same on every machine |
| **Other agents** (Codex, Cursor) | `AGENTS.md` states the rule; their own sandbox settings | equivalents not checked |

Not in the vault, also for safety: hooks committed in a vault are code that runs on every machine
that clones it. Generating them from a2kay's own templates means a cloned vault never ships code
that runs on its own; a2kay upgrades the templates in one place.

## 14. Repo mode — a knowledge base inside a project repository, 2026-10-09

Trigger: the owner's `lifesim` project (`~/Workspaces/lifesim`, a browser life sim) needs a game
design knowledge base inside its repository. Today it holds `DECISIONS.md` (one file, newest
first), `reports/`, `research_notes/<topic>/`, `demo/SPEC-v2.md`; it is not a git repository yet.

### What was already modelled, and what was not

| Piece | Status | Where |
|---|---|---|
| Coding teams as the first outside audience, repo vaults | decided direction | ADR 0042 |
| Many sessions on one vault without a hand-started server; no auto-commit, the repo's git is history | proposed design, open | bead `a2kay-dqn` |
| Repo vault = the project layer; tie-break for repo vs personal | drafted | §1, `user-journeys.md` P6 |
| Enforcement settings committed in the repo | drafted | §13 |
| The journey: setting it up, what goes in git, who validates, how teammates without a2kay work | **not modelled** | below |

### Layout

```
lifesim/                      the code repo = the knowledge folder (§8 role)
  AGENTS.md, CLAUDE.md        the team's, committed; a2kay writes only its managed region
  .claude/settings.json       committed
  knowledge/                  the vault, a plain folder in the repo's git
    .a2kay/config.toml        storage = "repo": never commits, never pushes
    .a2kay/ontology/          the game-design kinds (a pack, ADR 0042)
```

Derived indexes live in the per-machine data directory keyed by repo path, never in the repo.

### Verdicts

- ✅ **a2kay as structure, schema and search over files the repo owns.** That is what a repo
  vault adds over plain `docs/`: typed kinds, declared links, validation, fast search.
- ✅ **No scheduled jobs.** Nothing needs to run on a timer. Two things still must happen:
  the index catches up after `git pull` or a branch switch (re-scan changed files at session start,
  or the watcher), and validation runs before a commit.
- ❌ **Strict MCP-only for everyone in a repo vault.** A teammate without a2kay, or a Claude session
  without the server, edits the markdown directly in a PR; a committed deny rule would block them
  from the project's own docs. In repo mode **direct edits are allowed and validation is the
  guard**: `a2kay validate` as a pre-commit hook and in CI, reporting what a create or update
  would have refused. MCP stays the agent's preferred path when a2kay is attached.
- ❌ **ADR 0040's conflict lock in repo mode.** Merges belong to the team's git workflow; a2kay
  re-indexes and reports invalid files, never locks.
- untested: **one ontology for game design.** Candidate kinds from lifesim's own material:
  decision (already a core kind; replaces `DECISIONS.md` entries), research (reports +
  research notes), and game-specific ones — system, mechanic, need, trait, event — as a
  game-design pack. Needs a pass over `reports/` before naming anything.

### Proposal

`lifesim` as the first repo-vault pilot for `a2kay-dqn`: small, real, owned by the owner, no
teammates yet. It needs `git init` first.

## Sources

1. Basic Memory — https://github.com/basicmachines-co/basic-memory · https://docs.basicmemory.com/reference/mcp-tools-reference
2. Obsidian MCP — https://github.com/MarkusPfundstein/mcp-obsidian
3. Paperless-ngx usage/config — https://github.com/paperless-ngx/paperless-ngx/blob/dev/docs/usage.md · https://github.com/paperless-ngx/paperless-ngx/blob/dev/docs/configuration.md
4. DEVONthink Inbox — https://www.devontechnologies.com/blog/20210402-get-data-into-global-inbox · https://discourse.devontechnologies.com/t/importing-and-deleting-items-from-devonthink/5592
5. Calibre auto-add — https://www.mobileread.com/forums/showthread.php?p=3005447
6. Immich libraries — https://docs.immich.app/features/libraries/ · Syncthing folder types — https://docs.syncthing.net/users/foldertypes.html
7. Obsidian vault and attachments — https://obsidian.md/help/Getting+started/Create+a+vault · https://obsidian.md/help/attachments
8. `.git/info/exclude` — https://velvetshark.com/til/git-info-exclude-personal-gitignore · scratch workspace practice (community) — https://agentsroom.dev/blog/where-claude-code-keeps-its-scratchpad
9. Hindsight MCP — https://hindsight.vectorize.io/developer/mcp-server · Graphiti namespacing — https://help.getzep.com/graphiti/core-concepts/graph-namespacing
10. Claude Code memory — https://code.claude.com/docs/en/memory
11. Confluence personal space — https://www.atlassian.com/blog/archives/five_way_to_get_the_most_from_your_confluence_personal_space
12. Notion sidebar — https://www.notion.com/help/navigate-with-the-sidebar
13. Docs as code — https://writethedocs.org/guide/docs-as-code · ADRs — https://adr.github.io
14. Per-client separation (vendor blog, moderate trust) — https://www.yaps.ai/nl/blog/consulting-notes-confidential-clients · Obsidian forum — https://forum.obsidian.md/t/overlap-between-personal-and-work/28441
15. NSPE — https://www.nspe.org/career-growth/pe-magazine/july-2017/property
16. Zettelkasten forum — https://forum.zettelkasten.de/discussion/342/zettelkasten-and-copyright-does-my-company-own-part-of-my-notes
17. Claude Projects — https://support.claude.com/en/articles/9517075-what-are-projects
18. NotebookLM sources — https://support.google.com/notebooklm/answer/16269187
19. Khoj desktop sync — https://www.mintlify.com/khoj-ai/khoj/clients/desktop
20. Apple File Provider item fields — https://developer.apple.com/documentation/fileprovider/nsfileprovideritemfields · Drive for desktop — https://support.google.com/drive/answer/12178485
21. iCloud conflict naming — https://developer.apple.com/library/content/technotes/tn2336/_index.html
22. Atlassian Rovo MCP — https://github.com/atlassian/atlassian-mcp-server · Confluence drafts — https://support.atlassian.com/confluence-cloud/docs/create-edit-and-publish-a-page/
23. Notion MCP tools — https://developers.notion.com/docs/mcp-supported-tools · Notion Claude Code plugin — https://github.com/makenotion/claude-code-notion-plugin
24. Claudesidian — https://github.com/heyitsnoah/claudesidian
25. GBrain recommended schema — https://github.com/garrytan/gbrain/blob/master/docs/GBRAIN_RECOMMENDED_SCHEMA.md
26. Copilot Pages and Notebooks — https://support.microsoft.com/en-us/microsoft-365-copilot/compare-microsoft-loop-copilot-pages-and-copilot-notebooks
27. GBrain storage tiering and bootstrap — https://github.com/garrytan/gbrain/blob/master/docs/storage-tiering.md · https://github.com/garrytan/gbrain/blob/master/docs/guides/bootstrap.md
28. OpenClaw workspace — https://docs.openclaw.ai/concepts/agent-workspace · Hermes memory — https://hermes-agent.nousresearch.com/docs/user-guide/features/memory
29. Letta MemFS — https://docs.letta.com/letta-code/memfs
30. Karpathy, LLM Wiki — https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
31. fivetaku/llm-wiki — https://github.com/fivetaku/llm-wiki
32. GBrain remote MCP — https://github.com/garrytan/gbrain/blob/master/docs/guides/remote-mcp.md · install — https://github.com/garrytan/gbrain/blob/master/INSTALL_FOR_AGENTS.md
33. Basic Memory cloud sync — https://docs.basicmemory.com/cloud/cloud-sync
34. Obsidian Headless — https://obsidian.md/help/sync/headless
35. OpenClaw remote gateway — https://docs.openclaw.ai/gateway/remote
36. Claude Code Remote Control — https://code.claude.com/docs/en/remote-control
37. git FAQ, syncing a working tree — https://git-scm.com/docs/gitfaq
38. Obsidian sync options — https://obsidian.md/help/sync-notes
39. SQLite, how to corrupt — https://www.sqlite.org/howtocorrupt.html
40. iCloud Drive in Sonoma — https://eclecticlight.co/2023/10/25/macos-sonoma-has-changed-icloud-drive-radically/
41. Claude Code permissions — https://code.claude.com/docs/en/permissions
42. Claude Code sandboxing — https://code.claude.com/docs/en/sandboxing
