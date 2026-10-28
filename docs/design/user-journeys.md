# User journeys — where work happens, where files go, where knowledge is written

> **Decided in ADR 0046** (`docs/adr/0046-knowledge-folder-and-repo-vaults.md`). This file is the design record behind it; where they differ, the ADR wins.

2026-10-05. Status: **draft, one pass.** Picks and sources: `working-model.md`. Built from the decided rules (philosophy §6–7, ADR 0034,
`attachment-inbox` spec), the owner's live setup, and four role-played interviews (solo
consultant, non-technical remote user, developer on a 6-person team repo, the agent itself).
Persona interviews are model role-play, not user research: they find friction in the rules, they
do not measure how often it happens.

## 1. What is already decided

| Question | Decision | Source |
|---|---|---|
| Can an agent edit vault files? | No. The vault is owned by the server; every change goes through MCP. | philosophy §6 |
| Which folder does a Claude Code session open? | The workspace (a repo, a deck folder), not the vault. a2kay is attached. | philosophy §6 |
| How do files reach a remote server? | Per deployment: `file_path` on the same host, upload widget on claude.ai/Desktop/mobile (≤10 MB, not built), drop folder for large files, server fetch for URLs. | ADR 0034 |
| Do files leave the drop folder after adoption? | No. Deleting would propagate through sync; duplicates are skipped by content hash. | `attachment-inbox` spec |
| Team use | A separate deployment, one human per vault. | philosophy §7 |

## 2. Three folders, three owners

Every journey below touches three different places. The owner's setup on 2026-10-05 merged two of them; the "Today" column is that record, not the present (Drop is gone, see the amendment below).

| Folder | Owned by | Holds | Today |
|---|---|---|---|
| Vault | a2kay server | typed entities, attachments, git history | `~/Documents/Knowledge` |
| Inbox (drop folder) | the human, read by the sweep | binaries handed over from any device: recordings, scans, PDFs | `~/Documents/Drop/Inbox` |
| Desk (session folder) | the session | where a knowledge-only Claude session opens; scratch: transcripts, helper scripts, intermediate files | `~/Documents/Drop` — the parent of the inbox |

Merging the inbox and the desk causes three of the failures in §4: sessions are labelled "Drop",
agent scratch sits one level above an auto-ingesting folder, and agents put their own text output
into the inbox.

> **Amended 2026-10-28 (ADR 0046 section 3, owner):** Drop goes away. Its jobs split into Knowledge (the vault, through MCP), Import (the hand-over queue) and a workspace per project, `~/Workspaces/<project>` for every project, code or not (a plain folder the project entity names, not an entity kind; outside the vault's history and index). Desks, `Scratch/` and the "desk" folder below are superseded by that workspace; `Knowledge/` holds only `Vault/` and `Import/`.

## 3. Journeys

### J1 — Code repo session (client or team repo)

1. Agent consults the vault (`find`, `read`). Works.
2. Agent writes scratch (whisper output, a script). **Gap:** no rule names a scratch location, so
   it goes into the repo working tree — one `git add .` from pushing a personal transcript to a client.
3. User says "remember this". **Gap:** the agent has three targets with no precedence — a2kay,
   `bd remember` (repo CLAUDE.md), and Claude's own memory folder (global setup).
4. A fact about the codebase gets written to the personal vault. **Gap:** teammates never see it;
   when the person leaves, client internals stay in a personal vault with nothing marking them.

### J2 — Knowledge-only session on the laptop

1. User opens Claude in `~/Documents/Drop` because the history is there.
2. Voice memo → transcript → filed. Agent writes `memo.txt` and a script into `Drop/`.
   **Gap:** next to `Inbox/`; one wrong save and the transcript is auto-ingested as an
   `unlinked` binary instead of a searchable entity. `Drop/Inbox` today holds
   `client-call-audit-design.md`, a markdown design doc; who put it there is not
   checked — it may be this mistake, or a deliberate drop.
3. **Gap:** the global CLAUDE.md line "put a file there only when it belongs in the knowledge base"
   reads as an invitation to file text through the inbox.

### J3 — Phone / claude.ai (remote or no shared filesystem)

1. Capture a thought: `create`. Works.
2. Attach a PDF in chat. **Gap:** Claude reads the PDF but the server never receives the bytes
   (widget not built). The agent files a summary and reports success; the original is lost.
   The agent must say "I saved notes, not the file".
3. Get a produced file back (cleaned transcript). **Gap:** no return path. There is an inbox, no outbox.
4. Remote server, 30 MB file from Claude Code. **Gap:** `file_path` is absent (correct), widget
   is ≤10 MB, and nothing tells the agent where this deployment's drop folder is. Likely wrong
   move: base64 into a tool argument.

### J4 — Large file through the inbox

1. Drop a 150 MB recording into the inbox. Sweep adopts it as `unlinked` within ~2 min.
2. **Gap:** the folder looks unchanged. A non-technical user reads "nothing changed" as "it
   failed" and drops it again; dedup silently skips it, confirming the belief.
3. **Gap:** nothing tells anyone it arrived. Unlinked files pile up until someone asks.
4. **Gap:** the file lives twice (inbox + vault) forever; with call recordings on Drive this
   hits storage quota, and the user then deletes by hand, unsure which copy is the only one.
5. Same host: the user cannot tell whether a 150 MB file should go through `file_path` or the
   inbox. Two routes for one file on one machine.

### J5 — Agent breaks the vault rule

The only fence is a Claude Code `Write`/`Edit` deny on `~/Documents/Knowledge/**`. A shell
command (`cp`, `sed -i`, `cat >`) passes it, and auto mode actively tells agents to edit files
with shell commands.

## 4. Proposals

| # | Gap | Proposal | Without it |
|---|---|---|---|
| P1 | Inbox and desk share a folder | Split: vault, inbox, desk as three top-level folders. Desk is not synced and holds one subfolder per session (`<date>-<topic>`). Inbox is synced. | Scratch auto-ingests; sessions labelled "Drop". |
| P2 | Agent text goes into the inbox | Rule in global CLAUDE.md and in `intro`: inbox is for binaries a human hands over; agent-produced text goes through `create`. The sweep reports `.md`/`.txt` arrivals as likely mistakes. | Text becomes an unsearchable blob that can never be removed. |
| P3 | Shell writes into the vault | PreToolUse hook on Bash that refuses commands touching the vault root, with a message naming the MCP verb to use instead and the desk path. Same message on the Write/Edit deny. | One `cp` corrupts the vault outside history and validation. |
| P4 | "Remember" has three targets | One precedence rule: a2kay by default; repo docs when the repo declares shared knowledge (P6); `bd remember` only for facts about working in that repo's tooling. Stated in global CLAUDE.md and `intro`. | Notes scatter across three stores at random. |
| P5 | Inbox gives no feedback | Sweep moves an adopted file into `Inbox/Filed/`, and `intro` reports the unlinked count and oldest age. Spec change: the "never move" clause narrows to "never remove from the synced folder". **Test first:** that Drive and iCloud carry a move inside the folder as a move, not delete + re-add, and do not make conflict copies mid-sync. Fallback if they don't: leave the file and write one receipt file next to it (`<name>.filed`). | Users re-upload, stop trusting it; unlinked files rot. |
| P6 | Repo knowledge has no route | A repo vault (ADR 0042, `a2kay-dqn`): plain markdown in the repo, committed and reviewed through the repo's git, readable without a2kay. Tie-break: if it stays true and useful to a teammate after you leave, it goes to the repo vault; the personal vault keeps your own lesson and a link, tagged to the project. | Team knowledge hoarded in personal vaults; NDA content cannot be found and purged. |
| P7 | Agent does not know this deployment's ingress | `intro` states per deployment: `file_path` yes/no, widget yes/no, drop folder path as seen by the user, URL fetch yes/no, max sizes. | Agent improvises base64 or gives up without saying why. |
| P8 | Two routes on one host | On the same host, `file_path` for any size up to the store cap; the inbox is for other devices. Say so in `intro`. | Users and agents pick at random. |
| P9 | Link happens later or never | `attachment`/ingest takes an optional target entity, so a file is linked at arrival when the caller knows where it belongs. | Every file needs a second triage step. |
| P10 | No way out on remote | Return path: produced files downloadable from chat (MCP resource link) and, optionally, an outbox folder synced back. | Remote users cannot use what the agent made. |
| P11 | Remote chat upload loses the original | Until the widget works, the agent says so when it files only a summary. | Originals silently lost; extraction capped at `asserted`. |

## 5. On the owner's routing hunch

Hunch: personal global vault by default; knowledge in the repo only when collaborating or fine
sharing.

Sourced in `working-model.md` §1 (Claude Code memory layers, Confluence personal → team space,
Notion Private → Teamspace, docs-as-code).

- **Supported:** the global vault is the default home; a knowledge base inside the repo when
  collaborating. This is the direction ADR 0042 and bead `a2kay-dqn` already set: coding teams are
  the first outside audience, with repo vaults. Repo mode does not auto-commit (the repo's own git
  is history), so ADR 0040's conflict lock does not apply, and philosophy §7 "one human per vault"
  is listed there for rewrite.
- **Added:** inside a team repo the default flips for facts about the system — they go to the repo
  vault. Tie-break: if it stays true and useful to a teammate after you leave, it goes to the repo.
  The personal vault keeps the person's lesson and a link.
- **Correction (2026-10-05):** an earlier draft of this section called the hunch refuted, citing
  philosophy §7 and ADR 0040. That ignored ADR 0042 and `a2kay-dqn`.

## 6. Open for the owner

- Folder names for P1. Candidates from the interviews: desk → `Desk` or `Workbench`; inbox →
  `Inbox`, `Knowledge Inbox`, "Send to Claude"; vault → keep `Knowledge` (a non-technical user
  reads "vault" as a password manager — matters only for user-facing copy).
