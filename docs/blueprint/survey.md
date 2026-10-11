# Blueprint run survey: a2kay

Checkpoint set: `2167237668e8`. Answer every row with one of: yes · partly · no · n/a. Evidence is one line: a row id, a file, a quote. Anything worth a checkpoint goes in Lacks.

## experience

Did the run meet the owner's expectations of blueprint?

| id | question | answer | evidence |
|---|---|---|---|
| E1 | The report says, per stack, which tools the repo will use for each role (formatter, linter, types, tests, coverage) and what gets installed | partly | stack-python-uv.md lists a tool per role; what gets installed (rust-just, mise pins) surfaced only in fix text, not as a list |
| E2 | Every finding sits under its concern (gate, backlog, stack, ...), one table per concern, not one mixed list | yes | one file per concern under docs/blueprint/, README groups rows by layer |
| E3 | Each failing row names its remediation and who applies it (auto, agent, owner) | yes | every ❌ row carried a fix and auto/agent/owner, e.g. gate.runner agent, knowledge.adr-index auto |
| E4 | The chat carried only the plan table, owner decisions and mistakes; no prose recap of the report | partly | first plan message added a deps row and a launchctl note beyond the table; the owner then had to ask whether the skill was current |
| E5 | Nothing was asked of the owner that the agent could have found itself | partly | owner was asked to confirm the shelf version; the run should have shown the engine commit up front |
| E6 | The audit changed nothing outside docs/blueprint/ before the owner's yes | no | the audit left an untracked .beads.gate.lock outside docs/blueprint/ (shelf-b5f) |
| E7 | The report and the chat kept the layers apart: generic, stack-specific, framework-specific, agent harness | yes | summary rows: Generic / Stack-specific / Framework-specific / Agent harness |
| E8 | A stack or role with no standard was said plainly as 'no standard for this stack yet', not as a repo failure | yes | framework.mcp.architecture shown as 🔒 blueprint gap, 'no standard yet' |
| E9 | The run felt managed: the owner saw the summary and their decisions only, no narration of the process | partly | long remediation with several mid-run notices (shelf moved under the run, worker hand-backs) |

## completeness

Did blueprint cover what this repo needs?

| id | question | answer | evidence |
|---|---|---|---|
| C1 | The engine detected every stack the repo uses (name any it missed in the evidence) | yes | python-uv detected from pyproject.toml + uv.lock; mcp framework from fastmcp + FastMCP( |
| C2 | Every stack had a profile, and every role in it had a tool (name roles left untested) | partly | framework.mcp.architecture has no standard (shelf-pt0) |
| C3 | The concerns checked cover what matters here; name the concerns this repo needs that blueprint lacks | partly | missing: linter version parity with the shelf (shelf-bv5), CI/test-image uv version (shelf-3qq), bd database health (shelf-9g7) |
| C4 | Every framework in use (game engine, web framework) was detected and judged from its own profile, or named as a blueprint gap | yes | fastmcp judged from the mcp profile; its one open role named as a gap |
| C5 | Each 'not checked' row says why, and the reason is outside the repo's control | yes | the only 🔒 is the mcp architecture blueprint gap |

## correctness

Were the verdicts and remediations right?

| id | question | answer | evidence |
|---|---|---|---|
| R1 | Every verdict matches what you see in the repo (name rows you disagree with) | no | framework.mcp.framework-version passed with no protocolVersion test (shelf-n6i); backlog passed and beads-lint passed '0 issues checked' on an uninitialized bd database (shelf-9g7) |
| R2 | Every remediation is safe and complete as written (name ones that were wrong or partial) | partly | preset fix ('converge') needed a declaration for the shelf's own gate recipe (shelf-cld); uv-version fix text claims setup-uv reads required-version (shelf-3qq) |
| R3 | Remediated rows turned passing on re-check (name any that did not) | partly | all rows ✅ except gate.clean-clone: it clones HEAD and the remediation is uncommitted (shelf-83g); a fresh clone also fails on beads-lint (shelf-8q7) and untrusted mise.toml (shelf-45k); after commit ebc66f9 and shelf a6de08f, clean-clone passes in 168 s and every row is ✅ but the 🔒 mcp gap |

## cost

What did the run cost, and what should be a script?

| id | question | answer | evidence |
|---|---|---|---|
| K1 | The engine ran in under a minute (give the wall time) | yes | audit --write 1.9 s wall; the fresh-clone gate by hand 123 s |
| K2 | The agent did no repeated manual inspection a script could do (name it if it did) | partly | clean-clone verified by a hand-made snapshot clone (rsync of git ls-files) because the engine only clones HEAD |
| K3 | Bulk work went to a cheaper model where the harness allowed it (name the harness and model in the evidence) | yes | Claude Code Agent tool, model sonnet: ADR rewrite (22 files), make->just prose rewrite, PLR0917 fixes |

## Lacks

One line each: `blueprint lacks: <what>` (also filed as a bead in the shelf).

- blueprint lacks: framework.mcp.architecture standard (shelf-pt0)
- blueprint lacks: clean-clone verification of an uncommitted remediation (shelf-83g)
- blueprint lacks: ADR migration guidance for amend-style records, and a ## History check (shelf-h20)
- blueprint lacks: linter version parity between the shelf preset and its consumers (shelf-bv5)
- blueprint lacks: CI and test-image uv version check (shelf-3qq)
- blueprint lacks: guard vs helper distinction in guards-have-red-tests (shelf-i6k)
