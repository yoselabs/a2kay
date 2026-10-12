# Use-case scenarios

This folder holds a2kay's use cases. A use case is one thing an actor would state as a task:
"file meeting notes under a project", "trust the vault so its jobs run". Each one is written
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
3. **Every feature carries `@spec:<openspec capability>` tags.** The first tag decides the
   folder; the rest record the other capabilities it crosses. A bug fix's scenario also
   carries `@bug:<bead id>`.
4. **Actor tags**: `@agent` (MCP), `@owner` (CLI/menubar/daemon), `@scheduler` (jobs).
   **Cost tags** (pytest markers in `pyproject.toml`): `@net` (a real port), `@subprocess`, `@git`, `@slow` (over 3.5 s, with the reason in the scenario; `just test-slow`, outside the gate), `@model` (a real ML model; `just test-model`), `@macos`. The cost tags decide
   which gate a scenario runs in. Models stay fake by default, in a child a2kay too (`A2KAY_FAKE_MODELS`, set by
   `tests/conftest.py`): tag `@model` only when the scenario is about what the model ranks.
5. **Write from `STEPS.md` verbatim.** A step that is missing is proposed there, not coined
   inline.
6. **Names are fictional** (`Harbor migration`, `Acme`, `the ops team`). Never copy an
   example out of `openspec/specs`, beads or fixtures.

## Domains

The domains are named after what the code is about, and the same names are used for the
application code (ADR 0045). A feature file's own name says what the actor does
(`find_then_read`, `move_an_entity`); the folder says which domain owns it.

| folder | what it is about | specs (first tag) |
|---|---|---|
| `entities/` | the entity model, its kinds and ontology, writing and validating entities | entity-crud, optimistic-concurrency, entity-sensitivity, read-enrichers, asks, ontology-engine, validation-service, ingestion-constitution, bootstrap-ontology, ontology-packs, capture-kind, claim-kind, journal-kind, option-kind, question-kind, register-kind, signal-kind, source-kind, probe-kind |
| `index/` | search, the link graph and the derived stores built from the vault | vault-search, graph-index, id-links, store-lifecycle |
| `attachments/` | files held by entities: attach, read, inbox, projection | entity-attachments, attachment-inbox, attachment-pipeline, attachment-projection, resource-retrieval, managed-region |
| `jobs/` | the job runtime, scheduler, spoke, and the jobs a2kay ships | job-runtime, job-scheduler, job-spoke, change-events, vault-trust, profile-regen, profile-suggest, distilled-overlay, evidence-verification, llm-adapter |
| `history/` | git history, sync, audit, outside edits | vault-history, vault-sync, audit-log, surface-reconciler |
| `owner/` | the vault on disk and the server process: init, daemon, login item, bridge | vault-layout, owner-daemon-supervisor, owner-login-item, client-bridge, serve-single-owner, offline-deployment |
| `surface/` | how a client meets a2kay: the MCP tools, resources, intro, errors, feedback | discovery-handshake, mcp-surface, mcp-resources, read-only-verbs, self-correcting-errors, feedback-loop, fastmcp-native-composition |

`layer-contract`, `primitive-shelf` and `vault-remediation-process` are process specs and own
no use case. Scenario names must be unique within a domain folder: pytest-bdd names a test after
its scenario, and a duplicate name in one file silently drops the earlier scenario.

A scenario that states the right behaviour while a2kay still gets it wrong carries
`@known_bug:<bead id>`: it is a strict expected failure, so the run turns red the day the bug is
fixed and the tag must go. Never weaken a scenario to make it pass.

## History in scenarios

A plain scenario's vault has no `.git`. Its history is `RecordingHistory` (`tests/_history.py`):
the production `GitHistory` with only the `git commit` replaced by a record, so the refuse-list,
the LFS decision, the trailers and the lock run on every write (use-case-layer design
§3a-revised). After the scenario passes, a check fails it if any path was refused or held back,
history went degraded, or a touched path is missing from its commit. A verb refuses a secret
file's name (a `.env`, an `id_rsa`) before it writes (secret-names), so no verb's scenario should
reach history's refuse-list; one that writes such a file by hand carries `@expects_refusal`.

The `history/` domain and every `@git` scenario run on a real git vault. A plain
`uv run pytest tests/usecases` runs the rest on the recording history. `just check` and
`just test-fast tests/usecases` (`A2KAY_USECASES_GIT=1`) run every scenario on real git. A new kind of path name gets its row in the path-shape table in
`tests/services/test_history.py`, not a scenario.

Each domain folder is collected by one `test_<domain>.py` (`scenarios("<domain>")`), so every
feature is collected as soon as it is written. A scenario whose steps do not exist yet is tagged
`@pending` and reported as skipped; a missing step in an untagged scenario fails.
