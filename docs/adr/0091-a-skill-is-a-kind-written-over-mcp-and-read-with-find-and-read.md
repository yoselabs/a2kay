---
id: 0091
title: A skill is a kind, written over MCP and read with find and read
statement: A skill is a kernel kind (name = id, description to 1024 characters, status starting draft) loaded with find and read, never the client's Skill tool; its files are ordinary attachments, never run.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-20
---

# 0091 — A skill is a kind, written over MCP and read with find and read

## Context

The owner wants private and work-in-progress skills without a plugin repo each, loadable from mobile and desktop chat,
where no local skill folder exists. `intro(view="skills")` listed `.a2kay/skills/<name>/SKILL.md` folders: not
entities, so `find` could not search them, `read` could not open them, and the owner never edits vault files. The MCP
Skills extension (SEP-2640) and the Agent Skills format (agentskills.io) fix the shape of a skill. No chat client is
confirmed to speak the extension; tools are the portable channel, and whether server instructions reach a mobile model is
unconfirmed (a2kay-ckgf.1 records it). Epic a2kay-ckgf holds the spec.

## Decision

1. **`skill` is a kernel kind** (group `record`, file `Skills/{slug}.md`, no parent). It differs from `doc` by what it is
   (ADR 0042 item 12): it is an instruction set an agent loads by name, and the engine enforces a description limit and a
   status only it needs.
2. **Its id is its name**, a slug. No length rule: the standard's 64 characters has no consumer here.
3. **Fields.** `title`, `description` (required, at most 1024 characters, the standard's limit; third person, what it
   does then `Use when ...`), `compatibility` (free text: what it needs, such as code execution or the web), `status`
   (`draft`, `active`, `retired`; default `draft`).
4. **The ontology gains `max_length`** on string fields: a longer value is refused as `too_long` (block), naming the limit
   and the length.
5. **Supporting files are ordinary attachments** (templates, references, script source as text), within the standard's
   advisory 512 files and 16 MiB. a2kay stores them and never runs them. A skill whose scripts must run is a marketplace
   plugin: the entity is retired and names the plugin, so one copy is live.
6. **Reading.** `find(type="skill")` returns every status; a row carries the description and any status that is not `draft`.
   `intro(view="skills")` lists active skills only. An agent loads a skill with `read`. `find` searches the title and
   body, not the description (frontmatter is not indexed text), so a skill's body opens with when to use it.
7. **Origin is stated**, so a skill here is never taken for a client's local one: the kind's `when_to_use`, the skills
   view's `next` line, one sentence in the connection text (how and when to load), and the `intro` tool description.
8. **Default `draft`.** A new skill is not listed until the owner sets it `active`. This limits an agent-planted skill
   only in the `intro` list; `find` still returns drafts. The risk that an agent writes instructions another session
   reads is accepted: skill text is untrusted model input, like any entity body.

## Rejected

- `requires` and a per-client capability map (`.7`): `clientInfo.name` does not say what a client can do, and a filter on
  `intro` misses `find`, the main path. Needs go in `compatibility` and the body.
- A `version` field, an id length cap, a `compatibility` cap: nothing reads them.
- An `enum` on set members: nothing uses it once `requires` is gone.
- A per-kind attachments block (`text_only`, caps): the standard's limits are advisory and binary assets are allowed.
- `skill://` resources (`.6`): deferred until a client is confirmed to read resources.
- A `doc_type: skill`: cannot carry the description limit and the status.
- Files under `.a2kay/skills` only: invisible to `find` and `read`, and edited outside MCP.
- A separate skills MCP server, or a `get_skill` tool: a second deploy and auth, or a new tool.
- A warn-tier length finding: an agent could still write a 4,000-character description into every list.

## History

- 2026-11-19: proposed from the skills ontology design session (epic a2kay-ckgf, ticket .2).
- 2026-11-19: `intro(view="skills")` lists active skill entities (a2kay-ckgf.3); the `.a2kay/skills` folder and
  `VaultLayout.skills_dir` are gone. The owner's vault held no skill folders.
- 2026-11-20: trimmed after a Fable review (a2kay-ckgf.9), owner accepted it whole. Cut `requires`, `version`, the id and
  `compatibility` caps, the set-member enum and the per-client filter; the description cap went from 200 to 1024 (real
  descriptions run 300 to 900 characters); the default status went from `active` to `draft`; `find` rows show the
  description; the pitch gained a "when" clause and the `intro` description names a2kay skills.
- 2026-11-20: accepted by the owner after the merge into main. Renumbered from 0089, which the web-link ADR had taken on main meanwhile.
