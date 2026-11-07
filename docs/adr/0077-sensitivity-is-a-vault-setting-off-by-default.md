---
id: 0077
title: Sensitivity is a vault setting, off by default
statement: config.yml says sensitivity on or off; off (the default) admits every entity to every call and drops the sensitive argument and withheld counts from tools and replies; file marks stay.
concerns: [mcp-surface]
status: accepted
decided_by: owner
updated: 2026-11-07
---

# 0077 — Sensitivity is a vault setting, off by default

## Context

Entity sensitivity (private and restricted levels, withheld counts, the `sensitive` opt-in, the owner's consent prompt)
cost every agent tool-list bytes and every filing session friction, and the owner has little use for it today. Removing it
touches 46 Python files; keeping the data and switching the enforcement is cheap and reversible (a2kay-ba8o.41).

## Decision

1. **One setting, `sensitivity: on | off`, in `.a2kay/config.yml`; off unless the vault says on.** It is read once, when the
   vault is opened (a change takes a restart), like `embed_skip`. A YAML boolean means the same.
2. **Off means no enforcement, everywhere.** The visibility ceiling of every call admits everything (the CLI's already did), so
   nothing is withheld; a `sensitive` argument is ignored and no consent prompt is sent; the `sensitive` argument leaves
   the `find` and `read` schemas; `withheld`, `withheld_kinds`, `withheld_fields` and the `sensitivity` marks of rows
   leave replies; no sensitive exposure is written to the audit line. The tool list is built for the vault's setting
   (as `attach` is for the host).
3. **The data stays.** A `sensitivity:` value in a file, the kind-level defaults (a person's `relationship` is private,
   `base.yml` declares the field) and the rule that an agent cannot lower a mark are untouched. They take effect again the
   day the vault says `on`. No vault format changes (ADR 0051 bumps for a shape change; this is a key in a config file
   that an older a2kay ignores).
4. **The risk is accepted.** With the default, a person's relationship notes are visible to every agent that reaches the
   vault, the mobile app and Sol's instance included.

5. **On, a withheld private entity is offered by name, never opened.** A text `find` whose name matches a private entity the
   call may not see adds a row with its `ref` and `title`, `match: name`, `sensitivity: private` and `withheld: true`: no
   passages, fields or body, and a read of it is still `private_withheld`. A link to a near name that no visible entity
   answers to lists the same ref and title as a candidate. The agent links the entity instead of filing a twin
   (a2kay-ba8o.44). A restricted entity is never named: it stays out, uncounted by name.

## History
- 2026-11-07 — decided by the owner: little value in the module now, possibly later. Default off everywhere; an instance turns it on in its config.yml.
- 2026-11-07 — decided by the owner (a2kay-ba8o.44, from the 2026-11-05 filing report): with sensitivity on, a withheld match shows ref and title marked withheld, no body. Applied to private; restricted keeps its stricter rule (the owner approves each sight) until the owner says otherwise.
