# The Philosophy of a2kay

> The durable *why*. When a new AI capability lands and the identity feels
> threatened, or the same "am I redundant / over-engineering this?" doubt
> resurfaces — reread this before reacting. It is the answer to those recurring
> questions, written down so they don't have to be re-derived each time.

Companion docs: `CONTEXT.md` at the repo root (terminology), `node-model-architecture.md`
(structure), `retrieval-surface.md` (how knowledge reaches a client). This one
holds the positioning, the memory posture, the human UX, and the standing
answers to recurring existential doubts.

---

## 1. Identity, in one line

> **a2kay is the vendor-neutral, inspectable, deterministic system-of-record for
> a professional's knowledge — the thing that turns every lab's native memory
> into a *cache*, not the source of truth.**

It is not a memory feature, not a chat assistant, not a notes app. It is the
*layer that survives every vendor*, *reaches every AI*, and *runs real compute
none of them will* — the durable spine your career context hangs on.

It is a **storage layer with an API built for generative use**: finding and
searching the data must be easy for an agent, which is why there is a graph, an
index and retrieval. So a thing is stored once, and every way of looking at it
(a call, a project, a day, a week, a board) is a query over the same data, never
a second copy with its own state. A feature that needs a "view" does not get its
own storage (owner, 2026-11-06, while designing the task kind).

---

## 2. The layer model (the anti-panic device)

Most "is a2kay now redundant?" panics are a **layer confusion**: a new feature
in one layer is mistaken for a threat to a different layer. Keep these separate.

```
 4  session / workspace continuity   ← e.g. Claude Code desktop⇄mobile.
    (a vendor moves an AGENT SESSION      Moves a coding session, NOT your
     between devices)                     library. RIDES ON a2kay's vault.

 ═══════════════════════════════════════════════════════════════════════
    a2kay lives here (layers 0–3):
 ───────────────────────────────────────────────────────────────────────
 3  deterministic capabilities   jobs: transcribe wavs, project attachments,
                                  enrich, convert. Heavy compute over the corpus.
 2  memory / retrieval           graph + hybrid search (BM25+vec+RRF),
                                  backlinks, typed ontology, validation.
 1  portable access              ONE MCP server → Claude Code + claude.ai +
                                  ChatGPT + Gemini + any MCP client.
 0  durable library              files-canonical markdown + git. The server
                                  commits every write and pushes (ADR 0040).
                                  Exit cost = `kill a2kay`; the folder remains.
```

**Test any new lab feature against this ladder before worrying.** A layer-4
feature (continuity) is a *customer* of a2kay, not a competitor: if your vault is
a git folder, that feature carries it between devices for free.

---

## 3. What a2kay is NOT (and why that's deliberate)

- **Not lab-native memory.** That layer will be commoditized by every lab. a2kay
  does not try to out-feature it — it *outlasts and out-owns* it (see §4).
- **Not a workspace.** The vault is a backing store owned by the server, not a
  folder you code in (see §6).
- **Not multi-tenant.** Multi-*instance* (one deployment per person) — never
  RBAC/shared-vault. Publishing to N people = N deployments, not N writers.
- **Not the old K KB, and not back-compatible with it.** Greenfield product; no
  import bridge is a *feature* obligation. (Ratified 2026-07-05.)

---

## 4. The moat is not a feature

Features get cloned in a quarter. If a2kay were "perfect in Claude Code," a
platform could copy the surface. That is fine, because the moat is **three things
a feature cannot clone**:

1. **Your data** — the accumulated library. Nobody clones your corpus.
2. **Your ontology / methodology** — how *your* professional life is typed and
   connected. (The glossary discipline *is* this moat being poured.)
3. **The portability guarantee as a contract** — `kill a2kay` and you still have
   everything, readable, everywhere. Insurance against vendor lock-in — and
   *more* valuable the more one platform dominates, not less.

You are not selling a feature. You are selling **not being owned by whoever
wins.**

---

## 5. Memory posture: cache hierarchy, not competition

The sharpest recurring fear: *lab-native memory diminishes what I built; the AI
will prefer to store facts there.* The resolution is to **stop competing and make
lab memory a cache in front of a2kay.**

```
  lab-native memory  =  L1: cheap, automatic, ephemeral, per-vendor, opaque
  a2kay              =  system-of-record: durable, curated, portable, typed

  WRITE-BACK (promotion):  the agent flushes a fact into a2kay (create/update)
                           when it crosses a durability/importance threshold.
                           Lab memory proposes; a2kay disposes.

  READ-AUTHORITY:          the intro/constitution instructs the agent to consult
                           a2kay first and treat it as truth over native memory.
```

Both help each other — lab memory captures cheaply and continuously; a2kay is
where anything that *matters* lands and stays. This is the same pattern K's
`MEMORY.md` auto-memory already uses; a2kay formalizes it.

**The hard limit (accept it):** you cannot reach inside ChatGPT's / Gemini's
memory internals — you can't stop them writing or force them to read a2kay.
Read-authority is only as strong as the harness lets a constitution steer:

```
  Claude Code (CLAUDE.md, skills) ── strong
  claude.ai                       ── weaker
  ChatGPT / Gemini                ── weakest (prompt-level only)
```

So promotion is **agent-driven**, not a hook into lab-memory internals: the
agent, following the constitution, calls a2kay when a fact deserves permanence.

**Open doctrine (unresolved — the juicy thread):** the *promotion threshold
contract*. What crosses the bar into a2kay? Who decides — the agent
autonomously, or a confirm step? How does the constitution actually enforce
read-authority per surface? This is the next philosophy question to settle.

---

## 6. Human UX: access (MCP) ≠ workspace (folder)

The recurring confusion: *if everything is on MCP, which folder does a human open
in Claude Code — the vault, or a workspace?*

**The vault is owned by the a2kay server — like database files, you don't `cd`
into them.** Access and workspace are orthogonal *on purpose*, because your
knowledge must be reachable from work that lives elsewhere.

```
  Does the surface have a filesystem?
   ├─ YES (Claude Code): open your WORKSPACE (a client repo, a deck).
   │        a2kay rides as an attached MCP server — knowledge on tap.
   │        "Open the vault folder" = rare maintenance mode only.
   │
   └─ NO (claude.ai / ChatGPT / Gemini / phone): no folder exists.
            a2kay-over-MCP IS the entire interface. Endpoint only.
```

Prescribed usage:

- **Working on a project** → open the project workspace; a2kay attached,
  consulted, written-to.
- **Pure knowledge work, no project** → use claude.ai/mobile over MCP, *or*
  deliberately open the vault in Claude Code (the one legitimate "open the vault"
  case).
- **Curation / maintenance** → a local Claude Code session in the vault.

**Multi-device answer (beats folder-sync):** don't sync the vault folder across
devices. **Deploy each instance once (remote/self-hosted) as a hosted MCP
endpoint; every device and every AI attaches that endpoint.** Continuity becomes
free — one source of truth, nothing to sync, no cross-device merge. This is why
remote-exposure is a load-bearing item, not a nicety.

The git remote is a backup and the way a second machine catches up. The server
commits every write, pushes, and merges what the remote has. A merge conflict locks
the knowledge base until the owner fixes the files in the folder and runs
`a2kay sync` (ADR 0040).

---

## 7. Deployment stance

- **Multi-instance, single-writer-ish per instance.** You, a partner, friends, the
  public, a client team (~30 people) = separate deployments. One human per vault, plus
  the vault's own jobs/watcher.
- **The concurrency machinery is therefore justified — but by
  job-vs-human-vs-watcher *inside one vault*, not by multiple users.** `if_version`,
  `WriteGuard`, conflict files exist because an agent write, a background job, and
  an out-of-band Obsidian edit can collide in *one* vault. That edge is real and
  bounded; it is **not** over-built for this deployment. (If a2kay were ever
  truly solo-single-surface, that machinery *would* be over-built — it is not,
  because of jobs + watcher + Obsidian.)
- **a2kay as a productizable pattern.** It is the reference implementation of
  "typed, files-canonical, MCP-native knowledge/workflow server" — reusable for
  a public release and for a client-facing account-assistant substrate. So it
  earns its keep even if personal use stays modest.

---

## 8. Recurring doubts → standing answers

When these resurface (they will), here is the settled response:

| Doubt | Standing answer |
|---|---|
| "Claude Code shipped X — am I redundant?" | Check §2. Almost always a layer-4 feature that *rides on* a2kay, not a layer-0–3 replacement. |
| "Lab memory will win; AI prefers storing there." | §5. Don't compete — make lab memory an L1 cache that promotes into a2kay. Your moat is ownership+portability+determinism, not the memory feature. |
| "Why not just a folder of markdown + pre-commit hooks?" | That wins *only* at one-user-one-surface-in-CC. It cannot do: (1) semantic retrieval at scale (grep misses; proven in head-to-head), (2) reach ChatGPT/Gemini/claude.ai (they can't open a folder — MCP is the only bridge), (3) heavy jobs (whisper/docling). Those three are a2kay's reason to exist. |
| "The constraints/merge conflicts feel over-engineered." | §7. They're justified by job+human+watcher concurrency in one vault, not by multi-user. Bounded, not over-built. |
| "If it's perfect in CC, others clone it." | §4. Moats aren't features. Data + ontology + portability-guarantee are unclonable. |
| "Which folder does the human open?" | §6. The workspace, not the vault. The vault is server-owned; MCP is the access path; folder is for the task that lives elsewhere. |
| "It feels too orthogonal / I'm lost on identity." | The orthogonality (MCP-access vs folder-workspace vs vendor-memory) is the *design*, not a flaw. §1 is the identity; §2 is why the pieces don't overlap. |

---

## 9. Provenance

Distilled from an extended explore session (2026-07-08 → 2026-07-11) triggered by
Claude Code's desktop⇄mobile session-continuity release and Alex's resulting
"is a2kay redundant / over-engineered / lost in identity?" doubt. Positioning,
memory posture, and human-UX doctrine were worked out there and captured here so
the same questions get the same grounded answer next time. Open thread carried
forward: the memory-promotion threshold contract (§5).
