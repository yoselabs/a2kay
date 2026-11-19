---
id: 0089
title: A skill is a kind, written over MCP and read with find and read
statement: A skill is a kernel kind (64-character name, 200-character description, closed `requires` set) loaded with find and read, never the client Skill tool; its files are stored, never run.
concerns: [ontology]
status: proposed
decided_by: owner
updated: 2026-11-19
---

# 0089 — A skill is a kind, written over MCP and read with find and read

## Context

The owner wants private and work-in-progress skills without a plugin repo each, loadable from mobile and desktop chat,
where no local skill folder exists. `intro(view="skills")` listed `.a2kay/skills/<name>/SKILL.md` folders: not
entities, so `find` could not search them, `read` could not open them, and the owner never edits vault files. The MCP
Skills extension (SEP-2640) and the Agent Skills format (agentskills.io) fix the shape of a skill. No chat client is
confirmed to speak the extension (a2kay-ckgf.1 records which do); tools and server instructions are the portable channel.
Epic a2kay-ckgf holds the spec.

## Decision

1. **`skill` is a kernel kind** (group `record`, file `Skills/{slug}.md`, no parent). It differs from `doc` by what it is
   (ADR 0042 item 12): it is served to agents as an instruction set, and the engine enforces rules only it has.
2. **Its id is its name**: a slug of at most 64 characters (`id.max_length`).
3. **Fields.** `title`, `description` (required, at most 200 characters, third person, what it does then `Use when ...`),
   `requires` (a set of `code`, `files`, `web`; empty means instruction-only), `compatibility` (at most 500), `version`,
   `status` (`draft`, `active`, `retired`; default `active`: a skill is served as soon as it exists).
4. **The ontology gains `max_length`** on string fields and on a slug id, and an `enum` on a set limits each member. A
   longer value is refused as `too_long` (block) with the limit and the length; a longer id is `invalid_id`.
5. **Supporting files are attachments**, text only (templates, references, script source as text). a2kay stores and
   versions them and never runs them. A skill whose scripts must run is a marketplace plugin: the entity is retired and
   names the plugin, so one copy is live.
6. **Origin is stated**, so a skill here is never taken for a client's local one: the kind's `when_to_use` says it is
   loaded with `read`, not the client's Skill tool.
7. **Later tickets of the epic**: `find`/`intro` over skill entities, server-instructions wording, text-only attachment
   rule, `skill://kay/<name>/` resources, the per-client `requires` filter.

## Rejected

- A `doc_type: skill`: cannot carry the name, length and `requires` rules.
- Files under `.a2kay/skills` only: invisible to `find` and `read`, and edited outside MCP.
- A separate skills MCP server: a second deploy and auth for what `find` and `read` do.
- A `get_skill` tool: no new tools.
- Refusing the names `claude` and `anthropic`: only an upload to claude.ai needs it; nothing here uploads.
- A warn-tier length finding: an agent could still write a 400-character description into a phone list.

## History

- 2026-11-19: `intro(view="skills")` lists active skill entities (a2kay-ckgf.3); the `.a2kay/skills` folder and
  `VaultLayout.skills_dir` are gone, `init` no longer creates it. The owner's vault held no skill folders.
- 2026-11-19: proposed from the skills ontology design session (epic a2kay-ckgf, ticket .2).
