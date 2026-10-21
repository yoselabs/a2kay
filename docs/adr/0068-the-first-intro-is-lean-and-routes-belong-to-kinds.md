---
id: 0068
title: The first intro is lean: kinds by group, a find-first line, the kernel brief; routes belong to the kinds
statement: intro returns the owner, the kinds by group (names only), a find-first line, the kernel brief and a pointer; counts, recents, stats and engine rules leave it; a kind declares its own routes as data.
concerns: [mcp]
status: accepted
decided_by: owner
updated: 2026-10-21
---

# 0068 — The first intro is lean: kinds by group, a find-first line, the kernel brief; routes belong to the kinds

## Context

The first `intro` cost 8,688 characters on the owner's vault (`reports/grill/l0-diet.md`) and 6,484 on the test
fixture (19 kinds, 6 projects, a ~250-character profile, a ~350-character vault global). Twelve filing runs
(`l0-evidence.md`) used two things from it: `intro(kind=…)` before a first create (12 of 12) and the recents list
(12 of 12 found the project by a slug copied from a recents row, 0 by `find`). Nobody used the counts, the admission
ladder, the scopes, the stats or the stock copilot paragraph. The writing bullets caused one refusal in twelve runs,
fixed by the refusal alone. The recents list hid that `find` failed 6 times in 23 (an unbuilt index); it also invites
copying the last entity and hides a bad ontology. The seven routes were hard-coded in `discovery.routes()`, rendered
in one spelling; none of 16 route-shaped calls ran as typed at a terminal.

## Decision

1. **The first screen** (`intro()`, `FIRST_SCREEN`): `user` (the owner's profile; the fix note only when none
   exists); `groups`, the kinds by group, names only, no counts; `find_first`; `constitution`, the kernel brief and the
   vault's own `## global`; `next`. `copilot`, `skills` and `asks` join it only when there is something to send: a
   copilot text the owner wrote (the seeded stub is not sent), a skill, an open ask. `sections=` still asks for
   `ontology` (the kinds with their triggers and counts) and `stats`; `detail=True` sends every section.
2. **Groups are declared, not computed.** A kind says `group: <word>` in its YAML; the plugin's `plugin.yml` says
   `groups:` (word to one line, in the order shown). A kind with no group is named in `other`: no kind is hidden. The
   kernel's groups: `record` (conversation observation journal inbox doc source), `reasoning` (assessment question
   option decision experiment), `work` (project research list list_item), `people` (person org), `system`
   (profile ask). The report put the confusable pair observation / assessment in different groups; the brief
   states the contrast (point 4) instead of the cut.
3. **Find first.** "Find the project, person or org you file under with `find(type=…, text=…)` before reading or
   creating under it; never guess a ref." This is what the recents list stood in for. It requires `find` to degrade
   loudly on a cold index (ADR 0060, a2kay-6x01.32), which is already done.
4. **The kernel brief is four sentences:** an observation is dated and attributed, even when hedged, and a person's
   claim is an observation `attributed_to` them; an assessment is our judgement and could be wrong; options,
   decisions, questions and experiments are what we do about it; a call is a conversation (write its minutes), a
   dictation an inbox item, a document ours (`doc`) or theirs (`source`); and a rule that does not fit what you file
   is a `feedback`, never an invented value.
5. **Gone from the first screen:** the counts; the recents (`map.kinds`); `map.routes`; the engine's constitution
   (`ENGINE_RULES`, with the `engine_constitution` switch); the constitution's scope list; `stats`; `empty`. The
   admission ladder moves to the help of the ontology-editing verbs (`ontology register`, a CLI-only verb). The
   "Writing entities" bullets are deleted; a refusal teaches each rule, and the `link_not_found` refusal for a body
   link now says "a body link must name an entity that exists (a link field may name one not yet created)".
6. **Routes belong to the kinds.** A kind may declare up to three `routes: [{ask, verb, args}]`: data, not a call
   string. `intro(kind=…)` shows each as `{ask, call}`, spelled for the caller: `find(type="project", …)` to an MCP
   client, `a2kay find --type project …` to a terminal (principal `cli`). The kernel declares "latest" and "live"
   routes on `project`, `research` and `conversation` (conversation's "live" is the minutes still to write). The loader
   refuses, as a finding, a route whose verb is not a read verb or whose kind, field or `@class` does not exist; a
   contract test runs every declared route, over MCP and through the CLI's own parser.
7. **`intro(kind=…)` does not carry the `global` bodies.** The disclosure report added them there "since L0 no
   longer carries them". The first screen still carries both globals, so repeating them in every kind read is
   cost with no reader. If the first screen ever drops them, this clause is the one to revisit.
8. **The budget.** `_CEILING` in `tests/test_lean_l0_ontology.py` drops from 6,000 to 2,050 characters on the
   fixture above (1,974 measured, from 6,484); a test asserts the first screen carries no count, recent, stat,
   scope or engine rule. The tool list stays within its 13,312 B budget.

## Consequences

- An agent that does not call `intro(kind=…)` sees no field list and no route; it sees the brief and is told to call
  it. Evidence: 12 of 12 did.
- The recents are gone, so the first screen no longer tells an agent which project is current. A kind's "latest" route
  does, one call away; whether agents then search or guess is what the next eval measures (`a2kay-wl94.20`, on a
  300-500 node vault with the index built and unbuilt, today's intro as the control).
- Kind files are copied into a vault at install and a vault's file is left alone, so an existing vault shows its kinds
  in `other`, with no routes, until its kind files are refreshed (`a2kay migrate`, or the owner's edit). The plugin's
  group lines and the brief come from the installed a2kay and reach every vault.
- The owner's vault `## global` says "a link may name an entity not created yet, in a body or in a link field". The
  engine refuses that in a body. The sentence is the owner's to edit (the vault follows a2kay's rules); the refusal
  now states the rule meanwhile.
- `engine_constitution:` in `.a2kay/config.yml` is an unknown key, ignored.

## Rejected

- Keep the recents as a "New lately" line: it is the push the report warns about, and it hides a failing search.
- Names and one-line triggers for every kind on the first screen: the 12 runs asked `intro(kind=…)` for every kind
  they wrote, and the trigger did not resolve the observation / assessment cases the menu was meant for.
- Group the kinds by computation (by where they nest, or by use): a declared word is one the owner can read and
  change in the kind's own file.
- Routes as call strings in the YAML: one spelling, so a terminal reader gets the wrong one.

## History

- 2026-10-21: proposed (`reports/grill/l0-decision.md`, `l0-challenge.md`; a2kay-6x01.23). Built on a branch for the
  eval that decides it; not in force until the owner says yes.
- 2026-10-21: accepted by the owner; measured in filing eval 3 (usage errors 104 -> 11, calls per run roughly halved, kind agreement unchanged).
