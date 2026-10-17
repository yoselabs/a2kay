# Repo mode — experience design, trial project `lifesim`

> **Decided in ADR 0046** (`docs/adr/0046-knowledge-folder-and-repo-vaults.md`). This file is the design record behind it; where they differ, the ADR wins.

2026-10-09. Status: **draft v2, after Fable review.** Experience only; no implementation.
Companion to `working-model.md` §14. Inputs: four design passes (owner as game designer, coding
agent, setup and teammates, game-design documentation practice), one Fable review, and lifesim's
own research note `research_notes/Game design knowledge base/kb_organisation.md` (4,360 words,
2026-10-09), which v1 of this draft missed.

Repo mode = an a2kay vault as a plain folder inside a project's git repository. The repository's
git and pull requests are history and review; a2kay adds kinds, declared links, validation and
search on top of files the repository owns.

## 0. Corrections to v1

- lifesim has **5** reports, not 4; "Events storyteller and immersion" has a report.
- "Game design knowledge base" is not an empty folder: it holds `kb_organisation.md`, a researched
  structure for exactly this knowledge base (folder tree, document types, linking rules, verdicts on
  alternatives). v1 invented a parallel structure. **v2 starts from lifesim's own.**
- v1 marked `evidence → research` as supported by the kernel. The kernel's `decision.evidence` is
  `set[link[assessment]]`; a link to a research is refused.
- lifesim is a git repo with 3 commits, beads, and `CLAUDE.md` as a symlink to `AGENTS.md`, which
  already holds 3 managed blocks.

## 1. What lifesim already decided for itself (from `kb_organisation.md`)

| Piece | Shape | Notes |
|---|---|---|
| `design/vision.md` | one page: fantasy, ranked pillars, anti-pillars | pillars are sections, not entities |
| `design/loops.md` | one diagram of loops + resource flow | |
| `design/glossary.md` | types only, ~20–40 terms, banned synonyms | |
| `design/ideas/YYYY-MM-DD-slug.md` | status `raw/candidate/absorbed/rejected/parked`, pillars, systems | cheap inbox; agents never implement from here |
| `design/systems/<system>.md` | status, pillars, `depends-on`, `content:`; Intent, Model, **Rules** (`### events.R12 — name`, own status, SHALL sentence, GIVEN/WHEN/THEN scenario), Tuning notes, Open questions, Absorbed ideas | rule ids never reused |
| `content/<type>/<id>.yaml` + `content/schema/*.schema.json` | catalogue instances; **all numbers live here** | RimWorld Defs pattern |
| `DECISIONS.md` | kept; adds `Changes:`, `Expires:`, `Superseded by:` | split into files only when parallel agents write decisions |
| `design/runbooks/` | how-to for agents | |
| beads | `--spec-id design/systems/events.md#events.R12` | the work queue, linked to rule ids |
| `design/INDEX.md`, `content/INDEX.md` | generated | |
| `tools/kb_check.*` | generates indexes; checks links, statuses, rule-id uniqueness, rule↔test coverage | **this is the job a2kay would take over** |
| Linking | relative markdown links only, anchored to rule ids; no wikilinks | |

## 2. a2kay's role: the engine behind lifesim's structure, not a new structure

Verdict ✅: a2kay replaces `tools/kb_check.*` — kinds for idea, system, catalogue entry, decision;
validation of statuses, links, rule-id uniqueness and rule↔test coverage; generated indexes;
later, search and a bounded context read for coding agents.

Verdict ❌: a2kay's own layout (`knowledge/` with `pillars/`, `questions/`, `research/`) for lifesim.
The project has already chosen its layout and its reasons; a2kay must read that layout, not move it.

### When a2kay pays off (Fable, checked against disk)

- Today: 5 decisions, 5 reports, zero declared links. `grep` does what `find` would.
- The payoff is the coding agent asking "accepted rules for `needs`" and getting a bounded answer
  instead of reading `DECISIONS.md` and five reports. That needs server code to exist; `demo/` is
  HTML+JS. **Payoff starts at the first implemented system**, roughly 20 decisions / 6 systems.
- **Minimum valuable version now:** kinds for lifesim's document types + `a2kay validate` in
  pre-commit and CI, with no server, no MCP, no index. Everything else waits until W4 can be run.

## 3. Kinds, mapped to lifesim's types

| lifesim type | a2kay | Verdict |
|---|---|---|
| idea | new kind, leaf, `design/ideas/{date}-{slug}.md` | ✅ |
| system | new kind, `design/systems/{slug}.md` | ✅; rules: see §6 (open) |
| catalogue entry | YAML data under `content/`, validated by its JSON Schema, **indexed** by a2kay, not a markdown entity | ✅ |
| decision | kernel `decision`? lifesim keeps What/Why/Rules out in one file | untested: the kernel's guidance (Y-statement; Context/Decision/Consequences) and `evidence: assessment` do not fit; either a repo-local decision kind or lifesim adopts assessments. ADR 0042 forbids a pack retyping a core field |
| vision, loops, glossary | single documents | ❌ as kinds; plain files a2kay links to |
| open question | `Open questions` section on the system + a **bead** when it blocks someone | ✅ one queue (lifesim's `AGENTS.md` already routes blockers to beads). ❌ the kernel `question` kind here: a second queue |
| research report, raw notes | stay in `reports/`, `research_notes/` as plain files, linkable, full-text indexed | ✅ |
| playtest | later | — |

Ids: slugs (and dated slugs for ideas), never counters — two worktrees both creating `0007` merge
silently.

## 4. Workflows

| W | Flow | Verdict |
|---|---|---|
| W1 | Adopt a2kay on lifesim: add kind definitions + pre-commit/CI validate; nothing moves | ✅ |
| W2 | Research → decision: find existing notes first, then research, then a decision entry with `Changes:` | untested: find-first is discipline agents do not keep. Fix: validate warns when a new research or idea title is close to an existing one |
| W3 | A living system file: Intent → Rules with ids → Tuning notes; updated in the same change as its decision | ✅ as plain markdown. Enforceable only as a validate warning: a decision listing `Changes: systems/x` newer than `x`'s last change |
| W4 | Coding agent implements a rule: reads the system's accepted rules, writes a seeded test named after `needs.R3`, opens a bead with `--spec-id` | untested until server code exists. Rule ids give tests something to name; module-level `design: system/needs` was too coarse |
| W5 | "What did we decide about X": `grep` today; `find` + context read later | ✅ |
| W6 | Supersede a decision: `Superseded by:`; list everything citing it | untested; nothing superseded yet. Expect day-one decisions to be reversed often — make reversal cheap |
| W7 | Session with no topic: a dated idea file (`status: raw`) | ✅ lifesim's `ideas/` already answers this |
| W8 | Repo vs personal routing | see below |
| W9 | Parallel worktrees | ✅ slug ids; one item per line in frontmatter lists. Index keyed by `git rev-parse --git-common-dir` + branch, not worktree path (orphans, N warm-ups). untested |
| W10 | Validation as the guard | ✅ whole repo each time; CI validates the merge commit; errors as `file:line: error …  -> fix`; a new required field ships optional first |
| W11 | Teammate or agent without a2kay | ✅ relative markdown links render on GitHub; templates per kind |
| W12 | Server lifecycle | deferred with the server |

### W8 — routing, revised

- v1 rule "about this game → repo; about the craft → personal" fails: the Babylon traps
  (`demo/notes-babylon.md`) are craft, and a repo agent needs them without the personal vault attached.
- **Rule: reachability decides.** Anything an agent working in this repo must know goes to the
  repo, craft included. The personal vault gets what only the owner needs, and a copy of a general
  lesson worth keeping across projects, with a link back.
- Links go personal → repo only.

## 5. Operational findings

- **Install weight.** a2kay depends on `anyembed[llamacpp]`, `torch`, `transformers` (checked in
  `pyproject.toml`) and pulls its shelf packages from git. A pre-commit hook or CI step installing
  that is minutes and gigabytes. Fix: a validate-only install without the ML stack.
- **Generated indexes** committed into the repo conflict on every PR that touches a kind. Generate in
  CI or into an ignored path, or commit only from one place.
- **`AGENTS.md`** already carries 3 managed blocks; lifesim's own research cites evidence that long
  context files lower agent success. a2kay's block: ≤5 lines, pointing at the entry files. Writers
  must follow the `CLAUDE.md` → `AGENTS.md` symlink.
- **Two vault servers in one session** double the injected instructions; nothing budgets that.

## 6. Open — for the owner

1. **Where a system's rules live.** lifesim's research puts each rule as a heading in the system
   file's body (`### events.R12 — name`, with status, SHALL sentence and scenario) — readable on
   GitHub, one file per system. a2kay's axiom is that all structured data sits in frontmatter. The
   two conflict exactly here: a rule has an id, a status and links, so it is structured, yet lifesim
   wants it in the body.
2. Decision kind: repo-local kind keeping What/Why/Rules out, or the kernel's decision with assessments.

## 7. Conflicts with existing decisions

- philosophy §6, §7 — already listed for rewrite by ADR 0042.
- ADR 0040 (server-owned history, conflict lock) — not in repo mode; needs an amendment.
- Strict MCP-only (`working-model.md` §6) — personal mode only.
- The "everything in frontmatter" axiom — see §6.1.
