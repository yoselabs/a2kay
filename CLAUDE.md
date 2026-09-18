# a2kay — start here

**`AGENTS.md` is the canonical working agreement — read it first.** It holds:

- **§1 Definition of Done** — `make check` green across the whole codebase, no carve-outs.
- **§2 Conventions** — tests-first, `async def` verbs, the OpenSpec change flow, read-only real vault,
  the local primitive-shelf ledger, plus four code rules no linter here enforces (one notion of
  absence per value, a returned handle is part of the contract, two backends behind one surface
  return the same types, a reader over source accepts every spelling).
- **§3 The shelf — shared micro-software you consume.** How a2kay depends on
  [the shelf](https://github.com/yoselabs/shelf) (git + tag), co-develops locally (uncommitted path
  override), and **contributes back** (promote, don't fork). Reach for the shelf first; adopt only if
  DEEP · STABLE · WINS; promote substrate a second consumer would want — including when the dependency
  is correct and just made you type too much (`any-<domain>`, never `<lib>-extra`).

Design docs live under `docs/`; every change goes through `openspec/`.


<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:970c3bf2 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   bd dolt push
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

## Agent skills

### Issue tracker

Beads (`bd`) — the repo's own tracker. GitHub Issues are not used for task tracking. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `docs/glossary.md` carries the vocabulary, `docs/adr/` the decisions, `openspec/specs/` the behavior specs. See `docs/agents/domain.md`.
