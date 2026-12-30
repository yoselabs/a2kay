# Use-case step vocabulary

Every scenario under `tests/usecases/` is written from these phrases. Use them **verbatim**.
A phrase marked `implemented` has a step in `tests/usecases/steps/` (`world.py` the agent's Givens,
`calls.py` what agents do, `assertions.py` the Thens; `owner.py` the owner's folder, commands and
files, `serving.py` the server, `jobs.py` the scheduler, jobs and clock, `history.py` the remote
and background tasks, `supervisor.py` the menu bar; `conftest.py` imports them, and the two generic phrases from the
shelf: `{actor} calls "{tool}" with:` from `mcp_steps.steps`, `the call is refused with "{code}"`
from `a2effect.testing.steps`; the tag hooks are the `bdd-tags` plugin); a phrase marked
`pending` is agreed but has no step yet, and every scenario that uses one is tagged `@pending`
(collected, then skipped). A scenario that needs something this list does not say follows
"Rules for adding a step" below; it never coins a new phrasing inline.

## Conventions

- Refs are `type/id` (`project/7`). Names, titles and content are fictional: `Harbor migration`,
  `Acme`, `the ops team`. Never copy an example entity out of the old specs.
- **Actors.** `the agent` is a client over MCP. `someone else` is a second MCP session on the
  same server. `the owner` is a person at the CLI, the menubar or the daemon. `another machine`
  is a second clone of the vault that commits and pushes to the shared remote. `the scheduler`
  runs jobs.
- **Docstrings.** A `"""` block carries multi-line text: bodies, file contents, expected text.
  A block after a phrase ending in `with:` or `matches:` is a JSON object.
- **Tool calls.** `the agent calls "{tool}" with:` sends the JSON as the tool's own arguments,
  so one step covers every argument a tool takes. Before sending:
  - an `update` or `delete` without `version` gets the entity's current version, except an `update` whose
    arguments are only `ref`, `add` and `remove` (it needs none); each of a batch's `items` likewise, its `ref`
    and the call's own arguments beside `items` counting as its arguments;
  - `attach` or `body_file` as a bare name, or its `local_file` holding one (also in a batch's `items`),
    means the desk file of that name;
  - a `$` placeholder is replaced (see below).
- **Absent means empty.** A reply leaves out every empty value (`null`, `""`, `[]`, `{}`; `0` and `false`
  stay). A field a Then names that is absent satisfies `is not`, `does not contain`, `is ""` and `has 0 items`.
  A call may be refused; the refusal is remembered, never raised.
- **Placeholders**, in any JSON docstring or quoted value:
  - `$version_read`: the version of the agent's last read of the call's `ref` (`the agent has
    read`, `the agent reads`; a section read keeps it). `${version_read%~part}` is that version
    with the suffix `~part` cut off.
  - `$refusal_version`: `details.current.meta.version` of the last refusal.
  - `$next_cursor`: the `next_cursor` of the last `find` page.
  - `$next_line`: the line after the last line the last attachment read returned.
  - `$PORT`: the port of the server the scenario started (a free port when none runs).
    `$BIN`: the folder holding the fake programs.
- **The result** is the structured value of the last When step that produced one: a tool call,
  a resource read (`{"text": ...}`), a job run (what `run` returned). Text blocks a tool result
  carried after its first are its `notices` list. **The refusal** is the error envelope
  (`code`, `message`, `hint`, `details`) of the last refused call or failed resource read.
  **The output** is the last command's stdout and stderr; `the output field` reads stdout as
  JSON. `the entity "{ref}"` is a fresh `read` that does not replace the result.
- **Paths** are dotted: `user.status`, `link_counts.out:assessment:evidence`. A number indexes a list
  (`items.0.ref`; `-1` is the last item). `*` maps over a list (`items.*.ref`).
- **Comparing.** A string compares as is; any other value by its JSON text (`true`, `22`). A
  list compares to a comma-separated value (`"assessment/31, assessment/32"`), in order. `contains` on a
  list means some item contains the text. `is more than` compares numbers.
- **`matches:`** is a subset match: every key named must be present with that value; an object
  matches recursively; a list of objects matches when each expected object matches some actual
  item; a list of plain values must hold the same values, in any order. Keys not named are not
  checked.
- **Plurals.** `(s)` in a phrase means the word with or without its `s` (`1 attachment`,
  `0 attachments`).
- **Files of entities** follow the kernel plugin's layout, `Projects/{id}/README.md`: an explicit id
  (`Projects/8/README.md`), or the slug of the title when none was given
  (`Projects/harbor-migration/README.md`).
- **Fixture judgements.** A Given (or `the agent creates {n} {type} entities with:`) that makes a decision, question, assessment
  or option naming no record gets `source_lost: "fixture"` (ADR 0065), so a scenario about something else need not
  repeat it. A scenario about provenance sends its own `create`.
- **Articles.** A pending phrase that starts `a {type}` also matches `an {type}` (`an option`).
  The implemented `a {type} "{title}" with id "{id}" and body:` matches `a` only.
- **Generators.** `<filler N>` in a long body becomes N characters of filler words, no line
  break. `{i}` in the JSON of `the agent creates {n} {type} entities with:` is the entity's
  number, 1 to n. `{n}` in the template of `a local file "{name}" of {size}` is the line number.
- **Readings fixed when the steps were written** (where the text above left a choice):
  - Each actor is its own MCP session. A third session, the observer, makes the reads no actor
    asked for: `the entity "{ref}"`, `"{ref}" has ... attachment(s)`, `"{ref}" does not exist`,
    and the current version an `update` or `delete` is sent with. So no step consumes a notice,
    or records a version, the scenario did not ask for.
  - The result always carries `notices`, empty when the tool sent none.
  - The result and the refusal are those of the last call by either actor. The `find` rows
    (`the results are`, `among the results`, `the first result`) and `$next_cursor` are the
    agent's last `find` only: a call by `someone else` in between does not replace them.
  - A section read keeps its version too: `$version_read` is the version of the agent's latest
    read of that ref, whole or a section. In a `Then`, the ref is the subject's
    (`the entity "<ref>"`); for any other subject it is the agent's latest read of any ref.
  - A failed resource read is a refusal holding only `message` (MCP gives no envelope).
  - `outside the attach folders` narrows the folders a file may be attached from to the desk,
    and puts the file beside it.
  - `reachable from other machines` builds the server for HTTP on `0.0.0.0` (not same-host, so
    no `attach` argument); the sessions still reach it in memory.
  - `the refusal suggests` looks in `details.allowed`, each `details.findings[].allowed` and each
    `details.candidates[].ref`.
  - Every `{subject}` value has a step. `menu bar` is the menu model's fields (`status_line`,
    `restart_enabled`, ...). `last run of "<name>"` is the job's latest recorded run (`status`,
    `result`, `error`); `job "<name>" run count` counts its recorded runs of any status, so a
    dispatch refused for trust or a missing kind counts none.
  - Every scenario's vault is a git repository with history on: `git init`, `a2kay init`, one
    commit, then the build (README "History in scenarios"). `an empty folder the owner works in`
    is only a folder until the owner runs `git init` (so `a2kay init` can say it is not one).
    `, with its history in git` is the same Given; it says the scenario reads its history.
  - The world uses the CLI's instance, `default`, and the hermetic config home, so the owner's
    commands and the server meet on one lock and one derived folder.
  - `the owner runs "a2kay ..."` runs in this process (cwd the vault, output captured, the exit
    code from `SystemExit`). While a server serves the vault it runs on a worker thread, so the
    server answers it, and it goes to the server's CLI endpoint as it would beside a real one
    (the CLI decides from `cli.url` before it takes the owner lock, so this process's own lock
    does not let it through), and `a2kay sync` waits on the server.
  - `the vault is served over HTTP` is `a2kay serve --transport http --port $PORT` as a child
    process, ready once its `/healthz` says so; sessions then connect over HTTP.
    `over HTTP from this process` runs the same HTTP server on a thread here, until it is ready
    (or refused, or held by a blocker such as the conflict lock); `, paused at its "<stage>"
    stage` holds it at that readiness stage's first progress, and `the server resumes` lets it
    go on and waits until it has finished starting; `, and it refuses to start` waits for the
    refusal instead (the server stops, as the process would exit). A start again appends to the
    same log. `the server log` is that server's startup log (its stdout). Its models are fake
    and it runs no `models` stage, unless the scenario set `the model hub`: then the stage runs
    over the scenario's model cache and that hub. `with its job runtime` is the
    in-process server with the spoke bound and one scheduler on the scenario's clock and no
    poll loop: `the scheduler ticks` is one tick. Jobs it starts are real child processes.
  - `the job "<name>" runs with:` runs the job's `run` in this process over the routers
    (`JobContext`), not through the spoke.
  - `the clock moves on` moves one clock, wall time plus an offset: the scheduler's, history
    sync's, the supervisor's, and the timestamps the entity verbs stamp.
  - `the vault's remote is ...` serves the vault with the history-sync service on that clock.
    It answers an owner's `a2kay sync` at once; its periodic push and fetch run one pass per
    `the background push runs ...`. `the background file watcher runs once` is one burst of the
    watcher's handler over the files the owner put in the vault since the last burst.
  - `the server stops` closes every session, the stores and the owner lock; `starts` builds them
    again with the same services, so boot recovery and catch-up run.
  - `the owner answers the ask` is the owner's own MCP session setting the ask's `answer`.
- `Then` steps assert only on what the actor can see (results, refusals, output, files they
  read), never on internal stores.

## Parameter types

A parameter not listed here is free text. A listed one takes only these values.

| parameter | values |
|---|---|
| `{actor}` | `the agent`, `someone else` |
| `{who}` | `the owner`, `another machine` |
| `{place}` | `vault`, `config home`, `home`, `inbox`, `calls folder`, `attachment` (path `<ref>/<name>`) |
| `{file_state}` | `deleted`, `corrupted`, `truncated`, `over the size cap`, `still being written`, `a git-lfs pointer` |
| `{serving}` | `over HTTP`, `over HTTP from this process`, `over HTTP from this process, paused at its "<stage>" stage`, `over HTTP from this process, and it refuses to start`, `with its job runtime` |
| `{model_cache}` | `is empty`, `holds the pinned models` |
| `{model_hub}` | `serves the pinned models`, `fails with "<reason>"` |
| `{remote_state}` | `shared with another machine`, `removed`, `turned off`, `unreachable` |
| `{inbox}` | `an`, `a`, `no` (with `inbox` or `calls`) |
| `{behaviour}` | `comes up`, `dies on every start` |
| `{size}` | `<n> lines like "<template>"`, `<n> MiB of random bytes` |
| `{scheduler_step}` | `ticks` (one tick, then wait for the runs), `finishes its runs` (wait, no tick) |
| `{server_event}` | `stops`, `starts`, `resumes`, `stops answering`, `process dies`, `process exits because another owner holds the vault` |
| `{checks}` | `once`, `every second for <n> seconds` |
| `{lease}` | `lease "<token>"`, `the lease the last run of "<name>" returned` |
| `{task}` | `push`, `sync`, `file watcher` |
| `{when}` | `once`, `<n> seconds after the last commit`, `after failing for <n> hours` |
| `{subject}` | `result`, `refusal`, `entity "<ref>"`, `output`, `exit code`, `spoke status`, `server status`, `server log` (what the HTTP server printed since it started), `server start count`, `job "<name>" run count`, `fake "<program>" log`, `<place> file "<path>"`, and `<x> field "<path>"` where `<x>` is `result`, `refusal`, `entity "<ref>"`, `output`, `menu bar`, `tool list` (tools by name, then their arguments) or `last run of "<name>"` (`status`, `result`) |
| `{op}` | `is`, `is not`, `contains`, `does not contain`, `starts with`, `ends with`, `is more than` |
| `{value}` | any text, empty allowed (`the output is ""`) |
| `{presence}` | `set`, `not set` |
| `{is}` | `is`, `is not` |
| `{has}` | `has`, `lacks` |
| `{holds}` | `holds`, `holds no` |

## Given: the world before the scenario

| phrase | status | sets up |
|---|---|---|
| `a fresh vault served over MCP` | implemented | an empty tmp vault and one MCP session as `the agent` |
| `a {type} "{title}" with id "{id}" and body:` + docstring | implemented | an entity created through MCP |
| `a local file "{name}" containing:` + docstring | implemented | a file on the agent's desk (same host) |
| `the agent has read "{ref}"` | implemented | the agent remembers that version of `ref` |
| `someone else retitles "{ref}" to "{title}"` | implemented | a concurrent write from another session |
| `a {type} "{title}" with:` + JSON | implemented | `create` with `type`, `title` and the JSON (`id`, `parent`, `fields`, `body`, `attach`); must succeed. With no `body` and no `attach`, a kind whose `intro(kinds=[…])` says `body.policy: expected` gets the body `Notes on <title>.` |
| `a {type} "{title}" with id "{id}" and a long body:` + docstring | implemented | `create` with the docstring as body, `<filler N>` expanded; remembers the body |
| `a fresh vault served over MCP with the test plugin "{plugin}"` | implemented | the fresh vault with a test-only plugin (`tests/fixture_plugins/<plugin>`) installed before the server opens: `crm` adds `crm.stage` and `crm.last_contact` to a person as the aspect `crm.contact` |
| `a fresh vault served over MCP, reachable from other machines` | implemented | the fresh vault, served on an address other machines reach (no `attach`) |
| `a fresh vault served over MCP, with its history in git` | implemented | the fresh vault, under git with history on (`git init` before the build), like every vault; says the scenario reads its history |
| `an empty folder the owner works in` | implemented | the owner's world: an empty vault folder as cwd, tmp `HOME` and config home, a fake `bin/` first on `PATH` |
| `the owner works in another folder, with A2KAY_VAULT naming the vault` | implemented | sets `A2KAY_VAULT` to the vault; the owner's commands, and a server or client they start, run in a folder outside it (`docker exec a2kay a2kay ...`) |
| `a vault with no jobs` | implemented | a git vault made as `a2kay init` makes it (no job in it: a2kay's own run from its package, ADR 0080), committed |
| `the vault is served {serving}` | implemented | `a2kay serve --transport http` as a child (its models fake, through `A2KAY_FAKE_MODELS`), or the same HTTP server on a thread here (optionally held at a readiness stage), or the in-process server with its job runtime and an injected clock; `the agent` is a session on it |
| `the model cache {model_cache}` | implemented | points `HF_HOME` at a folder of the scenario's own, empty or holding the search models at their pinned commits; the pins keep the real repositories, commits and file names, with a few KB of fake bytes each |
| `a fake "{program}" on the path that exits {code:d}` + optional docstring | implemented | a shim in `$BIN` that logs its argv, prints the docstring, and exits `code` |
| `a fake "codex" on the path that answers in turn:` + docstring | implemented | a `codex` shim that answers as `codex exec --json` does: one agent message per call, the docstring's answers (split by a line `---`) in order, the last repeating; a new declaration restarts the count and its log; the codex adapter reports available |
| `a commit changing "{path}" lands in the a2kay checkout after the server started` | pending | a commit to `path` in a tmp clone of the a2kay checkout the server's identity was read from |
| `the vault's remote is {remote_state}` | implemented | a bare remote cloned by another machine; or the remote removed; or history sync off; or a remote that never answers |
| `the record merge git command times out once` | implemented | the next merge-tree command raises GitTimeout under its explicit limit; both sync commands report it and can retry |
| `another machine runs git "{arguments}"` | implemented | runs Git in the scenario's other disposable clone; arguments use shell quoting |
| `A2KAY_VAULT_REMOTE names a remote another machine pushed a vault to` | implemented | a vault (`a2kay init`, project `8`, a binary attachment through LFS) committed on another machine and pushed to a bare remote; `A2KAY_VAULT_REMOTE` names it, for a server to clone an empty vault folder from (ADR 0066) |
| `{inbox} {inbox or calls} folder is set` | implemented | sets, or unsets, the inbox folder the `adopt-inbox` job reads (`A2KAY_INBOX_DIR`) or the calls folder the `import-calls` job reads (`A2KAY_CALLS_DIR`) |
| `a supervised server that {behaviour}` | implemented | the menu-bar supervisor over a fake child, a fake probe and the injected clock |
| `a local file "{name}" outside the attach folders containing:` + docstring | implemented | a desk-side file in a folder the attach guard refuses |
| `a local file "{name}" in an agent scratchpad containing:` + docstring | implemented | a file in a Claude-Code-shaped session scratchpad beside the desk; the scratchpad pattern is the only thing that allows it |
| `a local file "{name}" in a Codex worktree containing:` + docstring | implemented | a file under `~/.codex/worktrees/<id>/<repo>` of a home folder beside the desk, with the default patterns |
| `a local file "{name}" in the Codex folder outside its worktrees containing:` + docstring | implemented | a file under `~/.codex/sessions`: Codex's own folder, which no pattern allows |
| `a local file "{name}" in the home folder's .ssh containing:` + docstring | implemented | a file under `~/.ssh` of that home folder |
| `a local file "{name}" of {size}` | implemented | a generated desk file: numbered lines from a template, or random bytes |

## Given or When: changes to the world, before or during the scenario

| phrase | status | does |
| `the next action review fails at "{stage}"` | implemented | injects one failure at `task index`, after the task file was written; the retry recovers the task |
| `the next job update fails with "{error}"` | implemented | refuses one in-process job update with `version conflict` or `invalid argument`; a conflict can retry in the same run, other refusals can reuse the paid answer next run |
| `the owner updates a record during the next model call with:` + JSON | implemented | makes a real owner update after the completion is obtained but before the in-process job receives it; supplies the current version as for a tool call |
| `two reviewers submit this action decision concurrently:` + JSON | implemented | sends the same version and review through two MCP sessions; a version conflict rereads and retries, retaining both returned task refs; exercised for confirmed and waiting |
|---|---|---|
| `{actor} calls "{tool}" with:` + JSON | implemented | calls `tool` from that session (see "Tool calls"); a `find` also remembers its rows for the result steps |
| `{actor} connects as client "{client}" through "{route}"` | implemented | makes that actor an MCP session named `client`, over HTTP (`"http"`) or through a stdio command |
| `the model hub {model_hub}` | implemented | replaces the one network call a pull makes: the fake hub writes the pinned fake bytes in four chunks, telling the progress, or fails with the reason; a server started from this process then runs its `models` stage |
| `the {place} file "{path}" is {file_state}` | implemented | deletes, corrupts, truncates (a real database cut short), makes sparse over the attachment cap, drops unsettled, or swaps for an LFS pointer |
| `the owner removes the test plugin "{plugin}"` | implemented | deletes the plugin's aspect files from the vault and has the server reload its ontology, as its file watcher does on that change |
| `the search index is not built` | implemented | keeps the search index cold: a text `find` meets what a cold start shows. Without it the world builds the index before a text `find`, as serve's warm service has by the time an agent asks |
| `the search index finishes building` | implemented | builds the cold index to the end (the build a refused text `find` began), as the warm service does in the background |
| `the server stops while the search index builds` | implemented | stops the server (as `the server stops`) while the build a refused text `find` began still runs: the held build is let go just after the shutdown begins |
| `the search index embeds {amount}` | implemented | the warm service's embedding pass over `one chunk` or `every chunk` of the built index (fake models) |
| `the embedder counts the texts it computes` | implemented | wraps the embedder (the hash one underneath) with a counter; a text read back from the embed cache is not counted |
| `the owner deletes the search index and keeps the embed cache` | implemented | stops the server and removes `search.sqlite` (and its WAL files); `embed-cache.sqlite` stays |
| `the embed cache is emptied` | implemented | stops the server and removes `embed-cache.sqlite` |
| `the graph index still holds "{key}" as a name of "{ref}"` | implemented | stops the server and writes one `node_key` row into the graph index by hand, as an older build's key rule left it |
| `the config home is deleted` | implemented | stops the server and empties the config home (the folder stays, as a lost volume leaves it): indexes, embed cache, trust, history status, audit log |
| `the vault's files and commit are noted` | implemented | remembers every vault file's content hash (outside `.git`) and the commit `HEAD` names |
| `the vault is at format {n} and its upstream is at format {m}` | implemented | commits format `n` in the vault, pushes it to a bare remote, and (when `m` differs) another machine's clone commits format `m` on top and pushes (Sol's state at 13 and 15, a2kay-sk1e) |
| `another server migrates and pushes the upstream just after this server reads it` | implemented | Mac and Sol start together: once this server has read the upstream's format, a second clone runs `a2kay migrate` and pushes, so this server's own identical migration push is rejected (a2kay-0fw0.6) |
| `the vault is at format {n} under git, with no upstream` | implemented | commits format `n`; no remote |
| `the vault is in a merge conflict on "{path}"` | implemented | two branches write `path` differently and the merge stops: git's MERGE_HEAD, the conflict lock |
| `another a2kay holds the vault` / `... and keeps serving` / `... and releases it during restart` | implemented | a second descriptor holds the owner lock's flock, as another process serving the vault would; the restart variants shorten the bounded wait and either retain the lock or release it only when startup has encountered contention |
| `the vault is not under git` | implemented | removes the vault's `.git` |
| `the vault has a commit its upstream lacks` | implemented | one local commit, so the vault and its upstream have diverged |
| `the vault's upstream is unreachable` | implemented | `origin` points at a path that does not exist |
| `the vault is copied aside` | implemented | a backup of the whole vault folder, `.git` included, in the scenario's folder |
| `the vault is replaced by the copy made aside` | implemented | stops the server and swaps the vault's contents for that copy (the folder itself stays); the config home is left as it is, so the indexes are newer than the files. `the vault's files, not its git history, are replaced by ...` leaves `.git` as it is |
| `the embedding model is replaced by "{name}"` | implemented | stops the server and gives the index a different model name, so its built marker no longer matches |
| `the chunk window is narrowed` | implemented | a smaller chunk size and overlap: the same notes now split into other chunk texts |
| `the search index is rebuilt from the vault` | implemented | the index's own `build` over the vault, as a first start or a repair does |
| `the vault's config turns sensitivity on` | implemented | adds `sensitivity: on` to the vault's config.yml before the server opens it (the product default is off); a served vault reads it at its next start (`the HTTP server restarts`) |
| `the owner installs the test plugin "{plugin}"` | implemented | puts the test plugin's aspect files back into the vault and has the server reload its ontology |
| `{who} puts the file "{path}" in the {place} containing:` + docstring | implemented | writes the file by hand, no verb; in the inbox it is aged one hour (settled); `another machine` commits and pushes it |
| `the vault holds ".a2kay/ontology/{name}.yml" as a2kay shipped it at format 12` | implemented | overwrites the vault's kind file with the copy a vault migrated at format 12 held (`tests/usecases/fixtures/kinds_at_format_12/`: conversation, record, ask) |
| `the owner runs "{command}" with the version of "{ref}"` | implemented | reads `ref` at the CLI, then runs `command` with `{version}` replaced by the version it read (split and update need one); remembers output and exit code |
| `the owner files the call "{id}" lasting {n:d} seconds with the transcript:` + docstring | implemented | `a2kay entity create` of a call conversation started at the instant its id spells, with the docstring as its transcript attachment |
| `the agent creates {n:d} {type} entities with:` + JSON | implemented | `n` back-to-back `create` calls from the JSON template |
| `the owner sets "{name}" to "{value}" in the environment` | implemented | sets an environment variable for the rest of the scenario: the owner's commands and a server they start see it |
| `the lock pins "{dist}" at "{version}"` | implemented | writes a `uv.lock` pinning that one dist (`the installed version` for what is installed) and points `A2KAY_LOCK_FILE` at it, so `doctor` compares the environment against it |
| `the owner runs "{command}"` | implemented | the CLI in process (`a2kay ...`) or `git -C <vault> ...`, split with `shlex`; remembers output and exit code |

## When: the action under test

| phrase | status | does |
|---|---|---|
| `the agent finds "{text}"` | implemented | `find` with `text`; remembers the results |
| `the agent reads the section the first result points at` | implemented | `read` of the first hit's first passage section |
| `the agent reads section "{section}" of "{ref}"` | implemented | `read` with `section` (may be refused) |
| `the agent attaches "{name}" to "{ref}"` | implemented | read the current version, then `update` with `attach.local_file` |
| `the agent attaches "{name}" to "{ref}" with the version it read` | implemented | the same, using the remembered version (may be refused) |
| `the agent reads attachment "{name}" of "{ref}" as text` | implemented | `attachment` with `format: text` |
| `the local file "{name}" now contains:` + docstring | implemented | rewrites a desk file |
| `the agent runs the route "{ask}"` | implemented | calls the `call` of the route with that `ask` in the last `intro(kinds=[…])` result (an MCP spelling: `find(…)`) |
| `the agent reads "{ref}"` | implemented | `read` of `ref` (may be refused); remembers its version |
| `the agent reads resource "{uri}"` | implemented | MCP `resources/read`; the result is `{"text": ...}`, a failure is the refusal |
| `the agent reads the first result` | implemented | `read` of the first row of the last `find` |
| `only the bundled jobs "{names}" run` | implemented | from here on the scheduler sees only these of the package's own jobs (comma-separated); every other test sees none unless tagged `@bundled_jobs` |
| `the job "{name}" runs with:` + JSON | implemented | runs that job once in process with the JSON as its args; the result is what it returned |
| `the job "{name}" runs through its SDK with:` + JSON | implemented | runs the job through its SDK in process, over the scenario's routers, with the JSON as its input |
| `the job runner runs "{name}" through {execution}` | implemented | runs a trusted job by name through the direct runner or loopback spawner; requires success; execution is `direct` or `loopback` |
| `the scheduler {scheduler_step}` | implemented | one scheduler tick at the injected time, or waits for the runs the change bus started |
| `the shared-record job "{name}" is claimed by another server` | implemented | two server objects over a shared in-memory claim store; the peer holds the named job, whose default claim declaration is True, including free jobs |
| `the coordinated job is requested through "{path}"` | implemented | requests the held shared-record job through standalone, loopback or scheduled dispatch with a fake execution boundary |
| `the coordinated job reports its holder without recording a run` | implemented | manual skipped report or scheduler holder log, and no run history |
| `a triggered job blocked by "{blocker}" retries with "{schedule}" scheduling` | implemented | holder or unreachable sync point; retains concurrent and later changes until a budget-allowed tick, with no schedule or a recent run |
| `the owner sees the waiting reason until the retained inputs run` | implemented | job_status exposes the in-memory reason before retry, including without history, and clears it after execution |
| `a scheduled "{provider}" job retries during a record-merge outage at "{source}"` | implemented | Claude and Codex scheduled jobs wait ten minutes after sync or real Git claim transport fails; claims learned during sync keep untried jobs waiting until timeout plus 300 seconds |
| `the clock moves on "{duration}"` | implemented | advances the injected clock (`30s`, `1m`, `1h`) |
| `the job "{name}" has failed {count:d} consecutive times` | implemented | seeds machine-local run history with failed runs, then advances beyond the warning cache |
| `the job "{name}" has run history:` + JSON | implemented | seeds ordered machine-local runs with `at`, `status` and optional `result`, then advances beyond the warning cache |
| `the job "{name}" last returned:` + docstring | implemented | seeds a successful machine-local run with that JSON result, then advances beyond the warning cache |
| `the scheduled model providers are ready` | implemented | fakes the capability boundary as usable without a provider process or model call |
| `sync reports "{state}"` | implemented | seeds the machine-local sync snapshot with a time, two pending changes and a fictional file |
| `the HTTP server restarts` | implemented | closes the sessions and stops the server of `over HTTP from this process`, then starts it again on the same vault and config home; the agent connects anew |
| `the server {server_event}` | implemented | stops or restarts the in-process server; lets a held one go on (`resumes`); or what the supervised child does |
| `the first HTTP health probe sees a closed listener` | implemented | refuses exactly the first health probe at the scenario's port, covering the gap between a startup stage event and the HTTP listener |
| `the owner starts the server from the menu bar` | implemented | the supervisor's start |
| `a menu bar watching job warnings` | implemented | stats intro feeds a persistent warning monitor; the OS notification seam records messages |
| `peer "{server}" last reported "{age}" ago and status fetching is "{fetch}"` | implemented | exchange a heartbeat through the git boundary fake with the injected clock; fetch is `available` or `unavailable` |
| `the menu bar checks job warnings` | implemented | poll the same stats surface; `menu bar` exposes `notification_count` and `warning_lines` |
| `the menu bar restarts its warning watcher` | implemented | reopen the persisted warning identities without clearing recorded notifications |
| `the server finishes pulling its models` | implemented | the supervised server's /healthz stage ends: its probe answers up from then on |
| `the search warm-up runs at once, and its rerankers {behaviour}` | implemented | cuts the warm service's settle window and tick to nothing; a reranker load then waits until `the rerank warm-up finishes`, or fails as a missing model does (`wait until released`, `fail to load`) |
| `the search warm-up runs at once, and its embedder holds after {n} batches` | implemented | cuts the settle window and tick to nothing; the background embedder serves `n` batches (0 for none), then its next call waits for `the embedder is released` |
| `the embedder is held` | implemented | waits until the held call is reached and the pass reports it, so /healthz counts are those of the hold |
| `the embedder is released` | implemented | lets the held batch go and waits until the pass has nothing pending and idles |
| `the rerank warm-up finishes` | implemented | lets a held reranker load go, then waits until the warm-up has loaded both rerankers and the embedder, or failed |
| `the supervisor checks the server {checks}` | implemented | one supervise pass, or one per second of injected time |
| `a caller reaches the spoke with {lease}` | implemented | one MCP request to the spoke URL with that lease token |
| `a caller reaches the server` / `... as host "{host}"` | implemented | one MCP `initialize` to the HTTP server's URL, with no token, and the `Host` header it names (`$PORT` allowed) |
| `a caller reaches the CLI endpoint` / `... as host "{host}"` / `... from origin "{origin}"` | implemented | one MCP `initialize` to the URL in `cli.url`, with the `Host` or browser `Origin` it names; the status is read by `the server status is` |
| `the owner's browser asks for "{verb}" over the server's API:` / `... API as host "{host}":` / `... API from origin "{origin}":` / `... API from a page on another site:` / `... API from the UI's own page:` | implemented | one call of `/v1/<verb>` on the HTTP server as the UI makes it (`verb` is a spoke name such as `entity_read`): a GET of the docstring's arguments when `/openapi.json` gives the verb a GET and none is an object or array, else a POST of the JSON; the ETag and the content type are kept; the status is the `server status`, the JSON body the `result`. The tail names the `Host`, the `Origin` (`$PORT` allowed), `Sec-Fetch-Site: cross-site`, or the UI's own `Origin` with `Sec-Fetch-Site: same-origin` |
| `the owner's browser asks for "{verb}" again with the ETag it kept:` | implemented | the same call with `If-None-Match` set to the ETag the last owner call kept (empty when it had none) |
| `the owner's browser asks for "{verb}" again with the ETag it kept until it is answered 304:` | implemented | the same call, repeated (each 200 hands the browser its newer ETag) until the server answers 304: background work (history commit, watcher burst, search build, embedder) moves the revision after a write, so the first re-read is not always 304 |
| `the owner's browser opens "{path}"` / `... "{path}" as host "{host}"` / `... from origin "{origin}"` / `... from a page on another site` / `... from the UI's own page` | implemented | one GET of `path` on the HTTP server, redirects not followed; the status is the `server status`; the body, content type and `Location` are kept for the `page` steps. The tail is the API step's |
| `the page says "{text}"` / `the page does not say "{text}"` | implemented | the body of the last page the owner's browser opened contains (or lacks) the text |
| `the page is served as "{kind}"` | implemented | the last page's content type starts with `kind` |
| `the browser is sent to "{path}"` | implemented | the last page's `Location` header is `path` |
| `the background {task} runs {when}` | implemented | one pass of the history push (at a time after the last commit, or after an outage of that length), the periodic sync, or one debounced file-watcher burst |
| `the owner answers the ask "{title}" with "{answer}"` | implemented | sets `answer` on the ask with that title |
| `the owner splits "{ref}" into parts:` + JSON | implemented | reads the conversation's version, then runs `a2kay entity split --ref … --version … --parts <JSON>` (the owner's verb, never MCP); remembers the output and exit code |

## Then: what the actor sees

| phrase | status | asserts |
|---|---|---|
| `the first result is "{ref}"` | implemented | the first `find` hit |
| `the embedder computed {n} text(s) since the last check` | implemented | how many texts the counting embedder computed since the last such step (it resets the count); `computed nothing` is 0, `computed texts` is at least 1 |
| `the search index and the embed cache are files in the config home, outside the vault` | implemented | both derived files exist under `$A2KAY_CONFIG_HOME`, the volume a container keeps, and not under the vault |
| `nothing is found` | implemented | `find` returned no items |
| `the section text contains "{text}"` | implemented | the last `read` body |
| `the sync ask holds the dropped text "{text}"` | implemented | decodes the last read ask's preserved bytes and checks the dropped text |
| `the section text does not contain "{text}"` | implemented | the last `read` body |
| `the text is:` + docstring | implemented | the last attachment text read |
| `the call is refused with "{code}"` | implemented | the last call returned an error with this code |
| `the refusal allows "{allowed}"` | implemented | `details.allowed` of that error |
| `the refusal carries the current title "{title}"` | implemented | `details.current.title` of that error |
| `the refusal carries the current digest but not the body` | implemented | `details.current` has `body_sha256` and no `body` |
| `"{ref}" has attachment "{name}" of type "{media_type}"` | implemented | a fresh read of `ref` lists it |
| `"{ref}" has {n} attachment(s)` | implemented | the attachment count on a fresh read |
| `the results are "{refs}"` | implemented | the last `find` rows' refs, in order |
| `"{ref}" {is} among the results` | implemented | `ref` is, or is not, among the last `find` rows |
| `the {subject} {op} "{value}"` | implemented | compares the subject (see "Comparing") |
| `the {subject} has {n:d} item(s)` | implemented | the subject is a list of that length |
| `the {subject} is {presence}` | implemented | the subject is present and not null, or absent or null |
| `the {subject} matches:` + JSON | implemented | subset match (see "`matches:`") |
| `the {subject} is under {n:d} bytes` | implemented | a size budget: the subject as the client gets it (a text as itself, anything else as compact JSON) is shorter than `n` bytes of UTF-8 |
| `the refusal suggests "{values}"` | implemented | each value is in `details.allowed`, a finding's `allowed`, or a candidate's `ref` |
| `"{ref}" does not exist` | implemented | a `read` of `ref` is refused with `not_found` |
| `the remote {has} the latest local commit` | implemented | the remote's `main` is, or is not, the vault's `HEAD` |
| `sync uses symlinked "{place}" paths` | implemented | `temporary`, `vault`, or `temporary and vault`: temporary schema folders and/or the vault use a symlink to the scenario's own real folder; restores TMPDIR and tempfile.tempdir afterward |
| `the vault has {count} extra loose git objects` | implemented | writes fictional unreachable blobs into the temporary vault's object store |
| `the vault has packed its loose objects and every original object is readable` | implemented | a sync or served push leaves at most 1,000 loose objects, some packed, and every seeded blob readable |
| `the startup history fetch takes {seconds} seconds` | implemented | restarts with a fetch held at the Git boundary; compares the requested timeout with simulated duration, without waiting real seconds |
| `the startup history fetch finishes` | implemented | releases that fetch and waits for the first background sync to finish |
| `the vault's files and commit are as they were noted` | implemented | every vault file's content hash and `HEAD` equal what `are noted` remembered |
| `the {place} {holds} "{glob}"` | implemented | some path, or no path, under that folder matches the glob |
| `at most {n:d} of the jobs "{names}" ran at the same time` | implemented | single use: from each job's returned `{start, end}`, no instant is inside more than `n` runs |
| `the last {n:d} commits name different sessions` | implemented | single use: the `A2kay-Session` trailers of the last `n` commits are present and distinct |
| `the last {n:d} commits name job "{name}" and one fresh run` | implemented | all `n` commits carry `job:<name>` and one shared 12-digit hex run id, different from the previous use of this step |
| `every part in the outline reads back the whole body, none repeated` | implemented | single use: reads each `outline[].id` of the last read; the parts joined equal the body the Given wrote, no id twice |
| `the text starts on the line after the last read` | implemented | single use: the last attachment read starts one line after the end of the read before it |

## Rules for adding a step

1. **Reuse first.** Most needs are a tool call (`the agent calls "{tool}" with:`), a CLI run
   (`the owner runs "{command}"`) or an assertion on a subject (`the {subject} {op} "{value}"`,
   `the {subject} matches:`). Write the scenario with those before proposing anything.
2. **Parameterize.** A near-duplicate of an existing phrase is a new value of one of its
   parameters (a new `{subject}`, `{file_state}`, `{server_event}`), not a new phrase. Constrain
   every parameter that sits next to another parameter or opens the phrase (`{actor}`,
   `{subject}`) to a fixed set of values, so no phrase can swallow another.
3. **A new phrase needs two uses**, in scenarios that exist, and must read as the actor's use
   case. The four `single use` phrases above are assertions no generic step can state; one
   more use, or a generic form, retires the label.
4. Add it here as `pending`, tag the scenarios that use it `@pending`, and run the vocabulary
   check. `implemented` once its step is in `steps/` and the `@pending` tags it alone
   caused are removed.

| `the owner installs "{count}" fictional discovery plugins with "{kinds}" kinds each` | implemented | installs fictional registered definitions and plugin metadata into the throwaway vault |
| `all "{count}" catalog entries are reachable without repetition` | implemented | follows the exact intro continuation calls, checks bounded pages and one revision, and visits each declared entry once |

| `the agent inspects connection instructions` | implemented | reads the real MCP initialize instructions; never invokes a model |
| `the owner installs "{count}" fictional discovery skills` | implemented | creates anonymous authored skills in the throwaway vault |
| `all "{count}" entries of the "{view}" view are reachable without repetition` | implemented | follows exact next calls for bounded asks/skills pages and checks complete unique coverage |
| `the agent follows the intro continuation with:` + JSON | implemented | invokes the exact returned call with the stated scope overrides, including refused cursor attempts |
| `the agent follows the discovery choice "{name}"` | implemented | invokes that card's exact typed next call; used for group and kind navigation |

| `the owner registers a fictional kind with "{count}" queryable fields` | implemented | registers a deterministic wide fictional schema in the throwaway vault |
| `the combined intro is exactly the requested read and write disclosure for:` + JSON | implemented | compares the selected combined contracts with one read and one write call, expanding scoped shared definitions and checking exact union and deduplication |
