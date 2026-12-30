# Use-case scenarios

This folder holds a2kay's use cases. A use case is one thing an actor would state as a task:
"file a conversation under a project", "trust the vault so its jobs run". Each one is written
as Gherkin and driven through the surface the actor really uses: MCP for an agent; CLI,
daemon or menubar for the owner; the job runtime for the scheduler. A single-call rule, such
as "an enum value outside the list is refused", is a unit test and does not belong here.

## Where a scenario goes

1. **One goal, one `.feature` file.** The main success scenario comes first. Extensions (the
   ways the goal goes wrong, or the variants) are further scenarios in the same file. A new
   case for an existing goal is added to that goal's file, never put in a new one.
2. **The folder is the domain of the goal's first `@spec` tag**, from the table below. The
   next writer can work out where a behaviour lives from the spec it belongs to, without
   reading the suite.
3. **Every feature carries `@spec:<capability>` tags.** The first tag decides the
   folder; the rest record the other capabilities it crosses. A bug fix's scenario also
   carries `@bug:<bead id>`.
4. **Actor tags**: `@agent` (MCP), `@owner` (CLI/menubar/daemon), `@scheduler` (jobs).
   **Capability tags** (pytest markers in `pyproject.toml`): `@net` (a real port), `@subprocess`, `@macos`.
   Every scenario in a reached suite runs in the normal gate; one limit of 10 s CPU per test includes
   subprocess CPU in the call phase. No duration tier. Models are always fake, in a child a2kay too (`A2KAY_FAKE_MODELS`, set by
   `tests/conftest.py`): what a real model ranks is an eval (`src/evals/`, `just eval models`, ADR 0067), never a scenario.
5. **Write from `STEPS.md` verbatim.** A step that is missing is proposed there, not coined
   inline.
6. **Names are fictional** (`Harbor migration`, `Acme`, `the ops team`). Never copy an
   example out of beads or fixtures.

## Domains

The domains are named after what the code is about, and the same names are used for the
application code (ADR 0045). A feature file's own name says what the actor does
(`find_then_read`, `move_an_entity`); the folder says which domain owns it.

| folder | what it is about | specs (first tag) |
|---|---|---|
| `entities/` | the entity model, its kinds and ontology, writing and validating entities | entity-crud, optimistic-concurrency, entity-sensitivity, read-enrichers, asks, ontology-engine, validation-service, ingestion-constitution, bootstrap-ontology, ontology-packs, inbox-kind, assessment-kind, journal-kind, option-kind, question-kind, register-kind, task-kind, observation-kind, source-kind, experiment-kind, skill-kind |
| `index/` | search, the link graph and the derived stores built from the vault | vault-search, graph-index, id-links, store-lifecycle |
| `attachments/` | files held by entities: attach, read, inbox, projection | entity-attachments, attachment-inbox, attachment-pipeline, attachment-projection, resource-retrieval, managed-region |
| `jobs/` | the job runtime, scheduler, spoke, and the jobs a2kay ships | job-runtime, job-scheduler, job-spoke, change-events, vault-trust, profile-suggest, call-import, distilled-overlay, evidence-verification, llm-adapter |
| `history/` | git history, sync, audit, outside edits | vault-history, vault-sync, audit-log, surface-reconciler |
| `owner/` | the vault on disk and the server process: init, daemon, login item, bridge | vault-layout, owner-daemon-supervisor, owner-login-item, client-bridge, serve-single-owner, owner-web-ui, offline-deployment |
| `surface/` | how a client meets a2kay: the MCP tools, resources, intro, errors, feedback | discovery-handshake, mcp-surface, mcp-resources, read-only-verbs, self-correcting-errors, feedback-loop, fastmcp-native-composition |

A `@spec:` tag is a capability label (ADR 0048): a name from the table above, not a document.
`layer-contract`, `primitive-shelf` and `vault-remediation-process` are process capabilities and own
no use case. Scenario names must be unique within a domain folder: pytest-bdd names a test after
its scenario, and a duplicate name in one file silently drops the earlier scenario.

A scenario that states the right behaviour while a2kay still gets it wrong carries
`@known_bug:<bead id>`: it is a strict expected failure, so the run turns red the day the bug is
fixed and the tag must go. Never weaken a scenario to make it pass.

## History in scenarios

Every scenario's vault is a git repository with history on, as production keeps one. Each write
runs the refuse-list, the LFS decision, the trailers and the lock, then **records** its commit
instead of running `git commit`, and LFS counts as ready (`_recorded_commits`, `conftest.py`). A
scenario that reads what git holds (a log, one commit for a batch, a version at a commit, a sync)
is tagged `@real_git` and commits for real; the `history/` domain is, whole. A child a2kay
process is never patched and always commits for real. Why (a2kay-jvwc, 2026-11-18, reversing
a2kay-myym): on the owner's Mac a git process costs at least 16 ms and a commit 46 ms, so real git
was two thirds of a write-heavy scenario (29 entity scenarios: 47 s on real git, 16 s recorded).
A verb refuses a secret file's name (a `.env`, an `id_rsa`) before it writes (secret-names).
`RecordingHistory` (`tests/_history.py`) remains for the unit path-shape table in
`tests/services/history/test_history.py`, where a new kind of path name gets its row, not a scenario.

Each domain folder is collected by one `test_<domain>.py` (`scenarios("<domain>")`), so every
feature is collected as soon as it is written. A scenario whose steps do not exist yet is tagged
`@pending` and reported as skipped; a missing step in an untagged scenario fails.
