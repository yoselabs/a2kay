# Issue tracker: Beads (`bd`)

Issues and specs for this repo live in **beads**, the repo's own tracker. Use the `bd` CLI for
all operations. Do **not** use GitHub Issues, `TodoWrite`, `TaskCreate`, or markdown TODO lists —
`CLAUDE.md` and `AGENTS.md` prohibit them, and a second tracking surface splits the queue.

Issue ids are prefixed from the repo name (`a2kay-<n>`). Run `bd prime` for the full command
reference and the session-close protocol.

## Conventions

- **Create an issue**: `bd create --title "..." --description "..." --type=task|bug|feature --priority=2`.
  Priority is `0`–`4` (`0` = critical, `2` = medium, `4` = backlog) — never `high`/`medium`/`low`.
  Use `--body-file -` for a multi-line description from stdin. Add `--acceptance "..."` and
  `--design "..."` when the skill produced them; `bd create --validate` checks the required sections.
- **Create a child**: `bd create ... --parent=<id>` for a task under an epic or a subtask under a
  task. Children inherit the parent's labels.
- **Read an issue**: `bd show <id>` (add `--json` for structured output). Comments come back with it.
- **List issues**: `bd list --status=open` (comma-separate for multiple: `--status=open,in_progress`),
  filtered with `-l/--label`, `-a/--assignee`, or `--json` for machine reading. `bd search <query>`
  matches text; `bd query` takes the query language.
- **Comment**: `bd comment <id> "..."`, or `bd comment <id> --stdin` for a piped body.
- **Apply / remove labels**: `bd label add <id> <label>` / `bd label remove <id> <label>`
  (`bd tag <id> <label>` is the shorthand for adding one).
- **Claim**: `bd update <id> --claim`. Assign to someone else with `bd update <id> --assignee=<who>`.
- **Close**: `bd close <id> --reason="..."`. Close several at once — `bd close <id1> <id2> ...` —
  rather than one call each.
- **Never** run `bd edit`: it opens `$EDITOR` and blocks a non-interactive agent.

## When a skill says "publish to the issue tracker"

Run `bd create`. If the work belongs under an existing epic or task, pass `--parent=<id>` so the
hierarchy is real rather than implied by the title.

## When a skill says "fetch the relevant ticket"

Run `bd show <id>`. The user will normally pass the id directly; `bd ready` lists what is
unblocked and available if they don't.

## Relationship to `openspec/`

Beads tracks *work*; `openspec/` holds the *specs and change proposals* that work implements.
They are not alternatives. A skill that produces a spec writes it through the OpenSpec flow
(`openspec/changes/<name>/`); a skill that produces implementation tickets writes them as beads.
When both exist, reference the change name in the bead's description so the two stay joined.

## Wayfinding operations

Used by `/wayfinder`. The **map** is one issue with **child** issues as tickets.

- **Map**: `bd create --title "..." --type=epic --labels=wayfinder:map`, holding the
  Notes / Decisions-so-far / Fog body.
- **Child ticket**: `bd create ... --parent=<map-id> --labels=wayfinder:<type>`, where `<type>` is
  `research`, `prototype`, `grilling`, or `task`. `bd children <map-id>` lists them.
  Beware label inheritance: a child inherits `wayfinder:map` from the parent unless you pass
  `--no-inherit-labels`.
- **Blocking**: `bd dep add <blocked-id> <blocker-id>` (equivalently
  `bd dep <blocker-id> --blocks <blocked-id>`). `bd blocked` lists everything with an open blocker;
  `bd dep cycles` catches a cycle before it strands the frontier.
- **Frontier query**: `bd ready` — beads computes it, returning open, unblocked issues. Scope to the
  map with `--parent` / label filters; first in map order wins.
- **Claim**: `bd update <id> --claim`, the session's first write.
- **Resolve**: `bd comment <id> "<answer>"`, then `bd close <id>`, then append a context pointer
  (gist + link) to the map's Decisions-so-far. `bd close <id> --suggest-next` reports what the
  close just unblocked.
