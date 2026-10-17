# Product-design ontology for a repo vault — first user `lifesim`

> **Decided in ADR 0046** (`docs/adr/0046-knowledge-folder-and-repo-vaults.md`). This file is the design record behind it; where they differ, the ADR wins.

2026-10-09, revision 3 (approved by the owner). Status: **decided by a2kay's ontology owner on
delegation from the owner** ("you are the one who should guide the ontology for the game design").
Ontology only; the engine work it needs is in §8 and not built. Companion to
`repo-mode-experience.md`.

Inputs: kernel kinds (`src/a2kay/bootstrap/packs/kernel/ontology/`), ADR 0027 (structure follows
cardinality), ADR 0038 (inline kinds, links declared), ADR 0042 (packs add kinds, never edit core
ones), ADR 0043 (one job per kind; a piece becomes its own entity only when something links to it or
it has its own status), lifesim's own research `kb_organisation.md`, Fable's review, game-design
practice (one page per system, requirement ids, numbers in data), and three rounds of lifesim
migration feedback (§10).

## 1. Principles

1. **Reuse a kernel kind when its job matches**; add a kind only for a job no kernel kind has.
2. **Generic over domain words.** The added kinds fit any software product, not only games.
3. **Frontmatter holds every structured value and link; the body holds prose.** A requirement's id,
   status and links sit in frontmatter; its sentence and scenario sit in the body.
4. **A piece gets its own file only when it has many siblings worth browsing alone**; otherwise it is
   an inline item of its owner (ADR 0027 legibility, ADR 0038).
5. **Slug ids, never counters.** Each session works in its own git worktree; two worktrees both
   creating `0007` merge without a conflict.
6. **Numbers live in data and config, not in knowledge.** The design names a knob, why, and its
   safe range; the value is in `content/` or the config file.
7. **The repository's git is the history.** No changelog sections; a2kay never commits.

## 2. Kinds

Three kinds of our own — the **product-design pack**, kept in lifesim's vault until a second
repository wants them — and kernel kinds every vault already has.

| Kind | Source | Job | Path (repo vault root = `design/`) |
|---|---|---|---|
| `pillar` | pack | a ranked experience goal the product must serve | `pillars/{slug}.md` |
| `system` | pack | one part of the product, player-facing or technical, with its requirements | `systems/{slug}.md` |
| `requirement` | pack, **inline** in `system` | one testable statement a system must satisfy, with its own status | inside `systems/{slug}.md` |
| `option` | kernel | an idea: something we could build, not decided | `options/{slug}.md` |
| `decision` | kernel | a choice made | `decisions/{yyyy}-{mm}-{dd}-{slug}.md` |
| `research` | kernel | an inquiry; its report is the body, raw notes are its attachments | `research/{slug}/README.md`, `research/{slug}/attachments/*` |
| `doc` | kernel | a document read whole: `doc_type` vision, loops, glossary, method (runbook) | `vision.md`, `loops.md`, `glossary.md`, `runbooks/{slug}.md` |
| `assessment` | kernel, later | a belief that could be wrong | `assessments/{slug}.md` |
| `experiment` | kernel, later | a playtest: questions and expected outcomes written before it runs; tests assessments | `playtests/{slug}.md` |

### Where things go that are not kinds

| Thing | Where | Why |
|---|---|---|
| A mechanic | a requirement of its system (`needs.R1 — needs decay over game time`) | a mechanic is a rule the system must follow |
| A quality target (60 fps, render scale never below 67%) | a requirement of the technical system (`system/renderer`) | functional and quality requirements are one kind |
| A setting's value (scale 67%, MSAA 4) | the config file named in the system's `config_path` | numbers drift in prose |
| A catalogue entry (need, trait, event, object) | `content/<type>/<id>.yaml`, JSON Schema in `content/schema/`, named by `content_dir` | game data the server loads |
| Why a value or a requirement was chosen | a decision about the system | a decision is the dated record of a choice |
| An open question | the system's `Open questions` section; a bead when it blocks work | beads are already the work queue |
| A tuning change | a dated line in the system's `Tuning notes`; the value in data | — |

### Why each kernel kind fits, and what was refused

- `option` for ideas: its status enum `proposed / designed / partial / built / refused / parked` is
  lifesim's idea lifecycle; `built_in` names the system that absorbed it; `refused_because` keeps the
  reason. One name per thing: the folder and kind are `option`, not "idea".
- `decision`: `about` (inherited by every kind) points at the systems and pillars it changes, so no
  core field is extended (ADR 0042); `derived_from` points at research; `chooses` / `refuses` point
  at options; `superseded_by` is required when status is `superseded`; `decided_by: owner | session`
  — an agent writes only `session`.
- `research`: status `open / concluded / dropped`; raw notes are attachments, not entities — nothing
  links to a single note and none has its own status.
- `assessment` and `experiment`, later: `decision.evidence` and `experiment.tests` take assessments; they start when the
  game has beliefs worth testing.
- ❌ a `tech` kind (revision 2): it differed from `system` only in whether it serves a pillar. Now
  `system` with `facet: tech`.
- ❌ technical parts as decisions: a decision is one dated choice; the renderer collects many
  choices and requirements over time, and decisions need something to be about.
- ❌ technical parts as assessments: an assessment can be wrong; "we render with Babylon" is the consequence of a
  decision.
- ❌ `inbox` for ideas: its job is "arrived unclassified, must be triaged".
- ❌ `question`: a second queue next to beads.
- **Beads never hold options.** A bead is work; an option is undecided. An idea filed as a bead
  becomes an option and the bead is closed with a pointer. Work on an option starts with a decision
  that `chooses` it; the bead cites that decision or the requirement it produces.

## 3. Requirements: inline in the system

A system has many requirements, each with its own status, cited by tests, beads and decisions. By
ADR 0043 that makes a requirement structured. By ADR 0027 one file per requirement would explode
`systems/` into hundreds of files nobody browses. So: **requirements are an inline kind in the
system's frontmatter, with the prose under a matching heading in the body.**

```yaml
---
title: Needs
facet: player                    # player | tech
status: accepted                 # candidate | accepted | retired
serves: [pillar/living-people]
depends_on: [system/time]
content_dir: content/needs
requirements:
  - id: needs.R1
    title: Needs decay over game time
    status: implemented          # candidate | accepted | implemented | retired
    decided_by: [decision/2026-10-12-needs-decay-model]
  - id: needs.R2
    title: A sleeping Sim's energy refills
    status: accepted
---
## Intent
…one paragraph: the player experience, which pillar it serves…

## Model
…entities and state, glossary terms only…

## Requirements

### needs.R1 — Needs decay over game time
The system SHALL lower each need by its decay rate per game hour (`content/needs/<id>.yaml#decay`).

Scenario: GIVEN a Sim with hunger 80 and decay 4/h, WHEN 5 game hours pass, THEN hunger is 60.

### needs.R2 — A sleeping Sim's energy refills
…

## Tuning notes
- 2026-10-14: hunger decay 5 → 4; Sims starved during long builds.

## Open questions
- Does mood read needs directly or through moodlets?
```

A technical system looks the same with `facet: tech`, `config_path` instead of (or beside)
`content_dir`, no `Tuning notes`, and quality requirements: `renderer.R2 — The frame SHALL hold
60 fps by lowering render scale, never below the floor in config`.

- Ids: `<system-slug>.R<n>`, never reused; a retired requirement keeps its entry with
  `status: retired` and `superseded_by: needs.R7`. Two branches adding `R4` to one file conflict
  visibly in git.
- Tests name the id (`test_needs_R1_decay`); beads use `--spec-id design/systems/needs.md#needs.R1`
  (an identifier, not a working anchor: GitHub's heading anchor includes the title).
- Agents implement only requirements with status `accepted`.

## 4. Fields

**`pillar`** — `title` (required), `rank` (int, required; 1 is highest), `status`
`accepted | retired`, `superseded_by` link[pillar]. Body: Statement (one line), Demands, Forbids.

**`system`** — `title`, `facet` `player | tech` (required), `status` `candidate | accepted | retired`,
`serves` set[link[pillar]] (required when `facet: player`), `depends_on` set[link[system]],
`content_dir` string, `config_path` string, `requirements` list[requirement].
Body sections, in order: Intent, Model, Requirements, Tuning notes (player), Open questions.
Condition: `accepted` requires at least one requirement with status `accepted` or `implemented`, and
every such requirement cites, in `decided_by`, a decision with `decided_by: owner` (or the owner
accepted it directly). An agent sets `candidate`; it never accepts its own requirement.

**`requirement`** (inline, key `id`) — `id` (required, `<system>.R<n>`), `title` (required),
`status` `candidate | accepted | implemented | retired`, `decided_by` set[link[decision]],
`superseded_by` string (another requirement id). Each item has a body heading `### <id> — <title>`,
and every such heading has an item.

**Kernel kinds** keep their fields; the repo overrides only their paths (§7).

## 5. Links

- In frontmatter: bare `kind/slug` (`system/needs`). a2kay's link parser reads it today, and GitHub
  shows it as text in the frontmatter table. `[[kind/slug]]` also parses, but is noise on GitHub.
- In the body: relative markdown links to files (`[needs](../systems/needs.md)`, naming the
  requirement id in the text), so GitHub and editors follow them. They are for readers; the graph's
  edges come from frontmatter.
- The repo vault never links into a personal vault: a teammate cannot resolve it.

## 6. Interim shapes until the engine work exists

| Gap | Interim | Becomes |
|---|---|---|
| A decision cannot link a requirement by id (§8.5) | `about: [system/x]` plus the requirement ids named in the body | a link field to `system/x#x.R3` |
| No assessments yet | `derived_from: [research/x]` | `evidence: [assessment/…]` where a belief is contested |
| No `design/.a2kay/` (repo mode not built) | files written in the target shape, nothing validates | `a2kay validate` in pre-commit and CI |

## 7. Layout

```
lifesim/
  AGENTS.md                      a2kay block, ≤5 lines (CLAUDE.md is a symlink to it)
  design/                        the repo vault
    .a2kay/config.toml           storage = "repo"
    .a2kay/ontology/             pillar.yml, system.yml, requirement.yml; decision/option/research/
                                 doc redefined with the paths in §2 (a vault definition wins)
    vision.md  loops.md  glossary.md
    pillars/  systems/  options/  decisions/  research/<slug>/  runbooks/  playtests/
  content/                       game data + JSON Schemas (not the vault)
  config/ or code constants      technical settings named by config_path (not the vault)
  demo/                          prototypes (not the vault)
```

## 8. Engine work this needs (beads under a2kay-fmj1)

1. Repo storage mode + serverless `a2kay validate` with an install that carries no ML stack, in
   pre-commit and CI — the minimum that pays (a2kay-fmj1.9, .10).
2. Slug ids in repo mode (a2kay-fmj1.11).
3. Path overrides without copying whole kernel kinds (a2kay-fmj1.12).
4. Per-item section condition: every inline item has its heading, and the reverse (a2kay-fmj1.13).
5. Readable addresses for inline items (`system/needs#needs.R1`) (a2kay-fmj1.13).
6. `a2kay validate --code`: requirement ids named in tests exist; report requirements with no test
   (a2kay-fmj1.14).
7. Generated indexes (a2kay-fmj1.16).
8. Later, with game server code: MCP server, context read for a system.

## 9. Research records

- A concluded research keeps its report verbatim as the body. It gains one section at the top,
  **Findings**: 5–10 lines, each a finding in our words with a link where one exists — the kernel's
  research guidance puts findings first, and an agent reads the top of a file. The rest is not
  restructured into Question / Why now / Approach: rewriting a record costs time and changes what it
  said. A new research uses the kernel shape from the start.
- Paths inside moved files are fixed mechanically; nothing else in the wording changes.
- Raw attachments may mention local paths in other repositories as plain text; they are a record. A
  design file (not an attachment) that needs another repository links its URL.

## 10. What this overrides in lifesim's own research, and revision history

| `kb_organisation.md` said | Now | Why |
|---|---|---|
| `design/ideas/` | `design/options/`, kind `option` | the kernel kind with the same job |
| keep `DECISIONS.md` until parallel agents write decisions | one file per decision now | sessions already run in parallel worktrees |
| rules only as body headings | id/status/links in frontmatter, prose under the heading | structured values belong in frontmatter |
| `tools/kb_check.*` | not built | `a2kay validate` is that job |
| hand-written or script-generated `INDEX.md` | later, generated by a2kay | §8.7 |
| `reports/`, `research_notes/` at the root | `design/research/<slug>/`, notes as attachments | one vault, one root |
| vision, loops, glossary as plain files | `doc` with `doc_type` | every markdown file in a vault is an entity |

Kept: relative body links, numbers out of prose, one concept per file, ids never reused, agents never
implement from an option, catalogue as RimWorld-style data.

Revisions, 2026-10-09:
1. First version: pillar, system, rule.
2. lifesim feedback: technical decisions had nothing to point at → `tech` kind; `tech.config_path`;
   paths in moved research fixed mechanically; status rule for accepted.
3. Owner: kinds must be generic → `rule` renamed `requirement`; `tech` merged into `system` with
   `facet`; mechanics, quality targets and settings placed (§2); research records (§9); interim
   shapes (§6).
