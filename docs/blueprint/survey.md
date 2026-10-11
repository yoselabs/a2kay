# Blueprint run survey: a2kay

Checkpoint set: `158804468464`. Answer every row with one of: yes · partly · no · n/a. Evidence is one line: a row id, a file, a quote. Anything worth a checkpoint goes in Lacks.

## experience

Did the run meet the owner's expectations of blueprint?

| id | question | answer | evidence |
|---|---|---|---|
| E1 | The report says, per stack, which tools the repo will use for each role (formatter, linter, types, tests, coverage) and what gets installed | yes | stack-python-uv.md: one row per role names the tool (uv, ruff, pyrefly, deptry, pytest, pytest-cov, codespell); nothing to install listed separately |
| E2 | Every finding sits under its concern (gate, backlog, stack, ...), one table per concern, not one mixed list | yes | README.md + gate.md, backlog.md, stack-python-uv.md, agents.md |
| E3 | Each failing row names its remediation and who applies it (auto, agent, owner) | yes | every ❌ row has remediation and fixed-by; no owner rows at all |
| E4 | The chat carried only the plan table, owner decisions and mistakes; no prose recap of the report | partly | chat will carry the summary + decisions; but this session sent progress lines on harness nudges |
| E5 | Nothing was asked of the owner that the agent could have found itself | yes | no question sent; the coverage doubt was settled by reading Makefile:19-21 |
| E6 | The audit changed nothing outside docs/blueprint/ before the owner's yes | yes | git status: only docs/blueprint/ new |
| E7 | The report and the chat kept the layers apart: generic, stack-specific, framework-specific, agent harness | yes | README groups Generic / Stack-specific / Agent harness |
| E8 | A stack or role with no standard was said plainly as 'no standard for this stack yet', not as a repo failure | yes | stack.python-uv.architecture: "no standard yet ... (shelf-435)" |
| E9 | The run felt managed: the owner saw the summary and their decisions only, no narration of the process | partly | --summary without --audit showed fewer failures than README (shelf-b7k); caught by re-running with --audit |

## completeness

Did blueprint cover what this repo needs?

| id | question | answer | evidence |
|---|---|---|---|
| C1 | The engine detected every stack the repo uses (name any it missed in the evidence) | yes | python-uv is the only stack; no package.json, no Dockerfile in root |
| C2 | Every stack had a profile, and every role in it had a tool (name roles left untested) | partly | architecture role open (shelf-435) |
| C3 | The concerns checked cover what matters here; name the concerns this repo needs that blueprint lacks | partly | no interpreter-pin check (shelf-0ac), CI manifest edits unchecked (shelf-ali), OpenSpec flow unchecked |
| C4 | Every framework in use (game engine, web framework) was detected and judged from its own profile, or named as a blueprint gap | no | fastmcp (pyproject) not detected; no framework concern ran (shelf-4sv) |
| C5 | Each 'not checked' row says why, and the reason is outside the repo's control | yes | only 🔒 is the architecture blueprint gap, a shelf gap |

## correctness

Were the verdicts and remediations right?

| id | question | answer | evidence |
|---|---|---|---|
| R1 | Every verdict matches what you see in the repo (name rows you disagree with) | no | stack.python-uv.coverage false fail (shelf-2hl); agents.worktrees passed on .git/info/exclude only (shelf-23e); backlog.strict-config flips run to run (shelf-28m) |
| R2 | Every remediation is safe and complete as written (name ones that were wrong or partial) | partly | bd config set import.auto writes the database, not config.yaml (shelf-28m); make blueprint in a container gate needed .beads/.claude in the image (shelf-02b); template block links a missing docs/adr/INDEX.md (shelf-u43) |
| R3 | Remediated rows turned passing on re-check (name any that did not) | yes | every row ✅ after commit f1d9705d; gate.clean-clone passed in 76 s (budget 228 s); only 🔒 is the architecture blueprint gap |

## cost

What did the run cost, and what should be a script?

| id | question | answer | evidence |
|---|---|---|---|
| K1 | The engine ran in under a minute (give the wall time) | yes | check --audit --summary: 43.7s wall |
| K2 | The agent did no repeated manual inspection a script could do (name it if it did) | partly | read ci.yml and Makefile by hand to test two verdicts the engine had judged |
| K3 | Bulk work went to a cheaper model where the harness allowed it (name the harness and model in the evidence) | yes | Claude Code, Agent tool, model sonnet: one worker for backlog.lint (172 beads), one for backlog.no-tracker-file (42 items) |

## Lacks

One line each: `blueprint lacks: <what>` (also filed as a bead in the shelf).

- blueprint lacks: --summary without --audit disagrees with the README (shelf-b7k)
- blueprint lacks: framework profile for MCP servers (fastmcp) (shelf-4sv)
- blueprint lacks: stack.python-uv.coverage misses coverage.py's own floor (shelf-2hl)
- blueprint lacks: gate.clean-clone evidence when the failure is outside make check output (shelf-615)
- blueprint lacks: interpreter pin for python-uv repos (shelf-0ac)
- blueprint lacks: CI may rewrite the manifest before running the gate (shelf-ali)
- blueprint lacks: backlog.lint evidence names the failing beads (shelf-nyk)
- blueprint lacks: agents.worktrees passes on .git/info/exclude, a clone-local file (shelf-23e)
- blueprint lacks: AGENTS.md block links docs/adr/INDEX.md that nothing generates (shelf-u43)
- blueprint lacks: gate.runs-blueprint guidance for a container gate (shelf-02b)
- blueprint lacks: backlog.strict-config flips on bd's duplicate import.auto rows (shelf-28m)
- blueprint lacks: python.md template writes the shelf's tools, not the repo's (shelf-3ez)
- blueprint lacks: consumers learn of a new checkpoint only when their gate goes red (shelf-pqu)
