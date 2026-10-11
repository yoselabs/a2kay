---
id: 0042
title: A pack ships a solution — kinds, importers, tools and screens
statement: A pack ships a finished solution (kinds, importers, tools, screens, skills), only adds to the core ontology, is versioned with migrations, budgets model calls, and the engine stays model-free.
concerns: [packs]
status: proposed
decided_by: Alex
updated: 2026-10-01
---

# 0042 — A pack ships a solution — kinds, importers, tools and screens

## Decision

1. **Contents of a pack.** Any of:
   - **kinds** and their declared links (what exists today);
   - **importers** — jobs that create or update entities of the pack's kinds from an outside source (mail, calendar, contacts, a form);
   - **tools** — deterministic code that acts on entities (a report, a dedupe, a status roll-up), callable by the agent and by a person;
   - **screens** — views over the pack's kinds (a pipeline board for a CRM, a kanban board, a form);
   - **skills** — instructions telling an agent when and how to use the above.
2. **Overlay, never edit.** A pack adds kinds under its own namespace and may add fields to a core kind only as a declared extension the core kind's owner can see; it never redefines a core kind or another pack's kind. Dependencies between packs are declared and installed in order.
3. **Versioned with its migrations.** A pack carries a version; a change to one of its kinds ships the migration of entities already written, run through the same validation as any write.
4. **Budgets.** An importer, tool or screen that calls a model declares a cost cap and a stop after repeated failures; estimates use the real number of entities, not a guess (GBrain incident 2026-05-20).
5. **The engine stays model-free.** Model calls happen in the host agent or inside a pack's declared, budgeted step — never inside the a2kay engine.
6. **Agent-built tools become pack tools.** When an agent writes a tool for the owner, it lands as code with tests in a pack (the owner's own pack by default), so the next run executes it instead of reasoning again.
7. **Screens are MCP Apps first; the `/ui` web surface comes later** (Alex, 2026-10-01). A screen is a tool carrying `_meta.ui.resourceUri` that points at a `ui://` resource the host renders in a sandboxed frame inside the conversation ([MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview), official extension since 2026-01-26).
   - **Every screen tool also returns a usable text and structured result.** Hosts without MCP Apps show only that. A screen adds a view; it never holds the only copy of the data.
   - **Host support, checked 2026-10-01:** renders in Claude (claude.ai), Claude Desktop, VS Code Copilot, M365 Copilot, Goose; ChatGPT web supports MCP Apps, but custom MCP apps need developer mode (Business / Enterprise / Edu). **Claude Code CLI does not render them** — it shows the text fallback only (open feature request "Preview tool should support rendering MCP Apps").
   - **Reachability:** claude.ai and ChatGPT reach a2kay only as a remote connector — the hosted endpoint of philosophy §6, not built yet. Claude Desktop chat and VS Code reach a local server. **The first proof host is Claude Desktop chat on a local a2kay.**
   - **Substrate:** FastMCP 3.4.4 (already a dependency) ships `fastmcp.apps`: `FastMCPApp` declares screens in Python (`@app.ui()` returning components, `@app.tool()` for the calls a screen makes back), `FormInput` builds a form from a Pydantic model, `AppConfig` / `ResourceCSP` / `ResourcePermissions` set metadata and sandboxing. The component layer needs the `fastmcp[apps]` extra (`prefab-ui`), not installed today ([FastMCP apps](https://gofastmcp.com/apps/overview)). A pack's screen can therefore be a Python declaration, not a hand-written HTML bundle.

8. **A web app is a client of the same verbs.** a2kay gets a browser front end for navigating the knowledge base and a catalog of installed packs. It reads and writes only through the REST `/api` surface derived from the same verbs as MCP (CLI for admin) — never the files directly. It hosts the same `ui://` pack screens through the MCP Apps host bridge (AppBridge / `@mcp-ui/client`), so one screen serves the chat and the web app. It needs a running HTTP server, so it belongs to server mode, not to clone-and-run.
   **Three ways to run, one behaviour** (Alex, 2026-10-01): started on demand as an MCP entry in `.mcp.json` (stdio), run as a server, or run as a desktop app. The web app exists only in the last two. Every mode calls the same verbs, so an agent and a person see the same behaviour.
9. **Packs are closed at launch** (Alex, 2026-10-01). No marketplace and no automatic install: a pack is files the owner copies into the vault — kind definitions into `.a2kay/ontology/*.yml` (loaded at start by `OntologyStore`), code into `.a2kay/jobs/*.py` (discovered by reading the source without running it, inert until the owner trusts the vault's job set, ADR 0018). The trust prompt is the only check on copied code; a stranger's file is still stranger code, and the import prompt-injection risk is unchanged.
10. **`consult` (GBrain calls it `think`) is an optional, budgeted verb that routes to a stronger model** (Alex, 2026-10-01, reversing a first "skill only" draft). GBrain's `think` searches pages and facts, makes one large-model call and returns an answer with citations plus conflicts and gaps. Its use in a2kay: an agent running on a cheap model calls `consult` when it has to dig into the knowledge base; a stronger model, configured by the owner, gathers the relevant facts **with references** and returns them; the cheap host model does the rest. It falls under item 4 (declared budget, stop on failures) and item 5 (a declared step, not the engine). It needs an API key the owner pays for separately from a chat subscription. A **skill** still teaches strong host models to research and cite without it, and the parts code can compute — statements with no evidence, conflicting statements on one entity — are one deterministic verb. Neither is built.

## Context

- Research: `K/Researches/190-agent-memory-vs-curated-library/` (readme addenda 6–8; `prior-art-packs-and-tool-building.md`, `gbrain-lessons.md`, `byterover-v3-to-v4.md`, `competitor-matrix.md`).
- Today: `src/a2kay/bootstrap/packs/{kernel,k}` hold kind definitions; bundled jobs live in `src/a2kay/bootstrap/jobs/` and declare the kinds they need (ADR 0037); a `/ui` web surface is a recorded follow-on of `serve-local-owner-bridge`.
- Competitor state: GBrain ships 8 schema packs (`pack.yaml`: page types, link types, filing rules, migrations) and a registry; Gmail/Calendar/Contacts are native code; connectors are not part of a pack. Ingestion plus markdown plus typed links is table stakes; what nobody ships is one pack that installs a working solution over shared typed data.

## Open — to settle before any mechanism ships

- **Pack format and location:** directory layout, manifest fields, where a user's own pack lives in the vault.
- **Trust.** Threats (R190 addendum 9):
  1. pack code — a trusted job is arbitrary Python with the owner's OS permissions; the lease limits only a2kay verbs and every job gets the same `jobs` scope; trust is per vault + hash of its jobs (ADR 0018);
  2. secrets — importer OAuth tokens must sit outside the vault and outside anything the agent can read;
  3. prompt injection through imports — imported mail becomes entities the agent reads as knowledge; imported content needs a low-trust marker and the agent must treat it as data;
  4. screens — host-sandboxed iframe with CSP, low risk.
  Proposed tiers: T1 declarative third-party packs (kinds, links, screens, skills; no code), open publishing · T2 code (importers, jobs, tools) first-party or reviewed + signed, with a per-pack lease scoped to its own kinds and secrets through an a2kay credential store · T3 the owner's own agent-built tools, run locally under today's trust. Whether T2 accepts third-party code at launch is the owner's call.
- **Outside systems (mail, calendar, contacts, Confluence).** Three shapes, undecided: copy records in (GBrain renders `calendar/YYYY/MM/…md`, `people/<slug>.md`); keep a pointer plus a searchable summary and fetch the full item on demand; or query the outside system live and keep nothing. Contacts differ: `person` and `company` already exist, so contacts means two-way sync with Apple / Outlook and a rule for which side wins a conflict. Creating calendar events is a2kay acting in the outside world — part of the trust model (a crafted email could lead the agent to send an invite) and needs a confirmation rule. `EntityStore` is written as "the interface every entity storage satisfies", and ADR 0036 anticipates a second storage, so another storage per kind fits the code — but its docstring and philosophy §1–§2 say the `.md` file is the only complete copy ("kill a2kay and the folder remains").
- **Confluence (and Notion) as a storage** (Alex, 2026-10-01): wanted, after developer use cases. The portability promise survives — kill a2kay and the pages remain in Confluence. What does not carry over: links work differently there (native page links and @mentions, not frontmatter fields); building the index means crawling the whole space (cost, rate limits, noise); people edit there freely, so validation can only report after the fact, never refuse; history is Confluence's page versions, not git. Needs a link model general enough for both storages before any work starts.
- **Audience** (Alex, 2026-10-01): first user is the owner; first outside audience is coding teams (project knowledge in the repo, shared knowledge bases for BA / QA / developers); professionals who must back up what they know are a later maybe. Needs repo vaults and many sessions per vault (`a2kay-dqn`).
- **Philosophy sections to rewrite on acceptance:** §1 (identity: platform, not only a system of record), §3 ("not a workspace", "not multi-tenant" — team knowledge bases are many writers), §6 (repo vaults are folders you code in), §7 (one human per vault).
- **First packs to prove it:** a CRM over `person` / `company` with a mail + contacts importer is the natural first one; a kanban over tasks second.
- **Extending core kinds:** the exact rule for a pack adding fields to `person` without editing it.

## Rejected

- **Library only, packs carry kinds.** Leaves a2kay competing with GBrain on structure alone, where GBrain already has 30k users, 8 packs and importers.
- **Packs edit shared kinds freely (Odoo `_inherit` style).** Upgrade breakage between modules is the most-reported pain in that ecosystem.
- **An engine-side model for curation or "dreaming".** ByteRover removed it (hangs, invented facts, provider config); GBrain's version is its self-described "highest-cost path".

## History

- 2026-10-01: proposed (Alex: "platform — packs with screens, importers and tools"; mechanism not yet designed). Amends `docs/design/philosophy.md` §1 and §3 once accepted.
