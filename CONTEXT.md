# A2K Glossary

The canonical vocabulary of A2K. Every domain concept has **exactly one** name here, and each
concept is defined in terms of the one above it — the vocabulary is a chain, not a bag of words.

**Rule of use:** a class, field, verb, wire key, or reason string that names a concept below MUST
use that concept's canonical spelling. When two words could name the same thing, the stray is a bug;
when two words name genuinely different things, both appear here with the distinction stated. This
file is the source of truth for a terminology review — code is expected to match it, not the reverse.

---

## The spine

### Model attempt

One job's `ctx.llm.complete` invocation, including an explicit retry. It reserves one slot from
that job's configured UTC-day limit before calling the provider; failures and interrupted calls
keep their slots. An absent limit is zero. This counts job completion attempts, not provider-internal
HTTP retries, harness turns, tokens, or dollars. Accounting lives in machine-local `runs.sqlite`,
independent of run-history retention (ADR 0078).

### Job warning

A live, computed problem on a server (ADR 0078), never an entity or an ask.
Pending call minutes age from arrival. The read-call completion point is the latest arrival (`created`)
of a call referenced by a task with firmness through `derived_from`. Calls with tasks or match asks
are done; later arrivals wait, and older calls count as read with nothing to file because the sweep
reads oldest first. Hand-made tasks without firmness and ask-cleanup commits do not advance this point. A capable server's budget refusal warns after two hours, overdue work after
24 hours. A local successful read with processed calls, no failed or blocked items and no remainder
also clears earlier calls that have transcripts, even when it produces no task; skipped calls without
transcripts warn about the missing transcript. Any valid, applicable job warns after three consecutive
failed runs, including successful processes reporting failed or blocked items, until the next good run.
The first-failure time names the oldest actually failed or timed-out run in that streak; when only
item failures were reported, it names the oldest such report. Network-only failures wait four hours
from the first failed run after the most recent success or non-network failure before raising an ask
or warning. Their exception types and causal chains determine the category, never error text;
every member of an aggregate failure must be a network failure. A successful run, including a
partial success, ends the network outage streak. Retries use the scheduler's one-minute exponential
backoff capped at one hour, even when the normal schedule is longer. Warning reads do not raise asks;
the next failing attempt after four hours raises the usual safe failure ask. Other failures keep
their existing threshold and ask behaviour.
An incapable server ignores its local failure streaks and budgets; it reports `provider_refused`
only when work has waited at least 24 hours, allowing peers time to complete it.
Each server publishes only machine-specific local issues to `refs/a2kay/status/<server-id>` on the vault
remote. A background service exchanges notes every three minutes; warning reads use memory only.
Overdue work is never published. Provider refusal is published only after a successful local run of
that job; stopped sync, budget refusal and repeated failures are published as local machine problems.
Peer warnings name their server and replace local provider-refused or overdue warnings for that subject.
Peer sync problems never lock local writes or produce a local STOP. Every server keeps a format-2
heartbeat note, including with no issues, with a UTC-aware `written_at`. A changed set of (subject,
code), or a new note format version, replaces it immediately; otherwise it refreshes every six hours,
preserving the issues' original since times. Notes remain parentless empty-tree commits, force-replaced
with a lease, outside vault branches. After a successful ref exchange, a format-2 peer note older than
36 hours warns `<server> has been silent since <time>` (`peer:<server>:silent`). A fresh note or deleted
ref clears it. Older note formats never imply silence. Failed exchanges keep the last known peer issues
but suppress silence warnings. The repair names the upstream remote's exact ref-deletion command to
retire a server permanently. Status-note identity uses `A2KAY_SERVER` when nonblank; otherwise it freezes
the first hostname in `<config-root>/a2kay/status-server`, outside the vault and shared across instances.
Network hostname changes cannot rename it. Job-claim identity is unchanged.
A peer completing call work clears its overdue or refusal warning. Sync locks or stopped sync appear immediately with files, since when, pending changes
and the repair. Warnings and lock refusals count every affected file and name only paths positively
indexed as normal, including inherited project sensitivity. Private, restricted, unindexed, deleted,
unreadable and uncertain paths are withheld; conflicted frontmatter never authorizes disclosure.
Warning text, status notes and server logs omit raw errors and lock reasons. Peer notes use fixed
wording with server, subject, code and since; a new server replaces its old note format even when
the issues are unchanged. HTTP diagnostics summarize findings; the owner's local CLI retains detail.
Intro, doctor, the web shell and MCP consume the same briefly cached list; MCP asks
the agent to tell the owner once per session and new problem. Capability checks use the job's pinned
provider and a three-minute cached CLI login probe; only a definite logged-out result refuses an
available adapter. Scheduled jobs an incapable server cannot run are left to peers without a failure
ask. Manual runs still fail loudly. Health read failures retain the last known list; sync and jobs
refresh independently. The web shell polls every five minutes. Scheduled full sweeps use the last
unscoped run persisted in the local sidecar, so event runs and restarts cannot postpone the backstop.

The menu bar polls the same stats intro in its background worker and shows full warning text in
the status row. It submits a native macOS notification through a fixed `osascript` script with text
passed as arguments: the login item runs unbundled Python. Locally persisted (subject, code)
pairs prevent repeats across app restarts and changing since times. A successful poll without
the issue rearms it; failed polls retain the previous state. Identities are saved before submitting
notifications to avoid repeats after restart; a failed OS submission remains visible in the menu.

### Job claim

One run's ownership of a job working on shared records, by job name. Job metadata declares
`claim: bool`, default `True`; a non-boolean falls back to `True`. Vault jobs, free jobs and
`adopt-inbox` are claimed by default. The machine-folder jobs `import-calls`,
`import-agent-sessions`, `archive-agent-sessions` and `verify-agent-sessions` declare
`claim: False` and run without claims or sync. A claim carries
the holder's server name (`A2KAY_SERVER`, otherwise the hostname) and a fresh token on each take,
including a retry by that holder. Release requires that token; takeover requires the token the
watcher observed. A scheduler may take over after the token stays unchanged for the job timeout
plus 300 seconds on its own clock, starting at first observation. Manual runs only report a holder.

Take → sync → run → sync → release only on a confirmed push, even if the run fails. Sync uses
`finish=False` and a 15-second fetch timeout. With no sync point (`off`, `untracked`, `no_remote`),
release and run without a claim. An unreachable sync point blocks a job needing an LLM unless its
resolved provider is `openai-compatible`: job pin → registry `llm.provider` → any-llm default.
Free jobs may run and repeat while the sync point is unreachable.
`ok`, `pending`, `degraded` are reachable; other configured states are treated as unreachable.
With `A2KAY_SYNC_MERGE=records`, agent jobs wait ten minutes during `offline` sync or an explicitly flagged claims outage, then run locally without a claim; the server shares one monotonic outage clock across jobs, resets it on a successful remote reach, and starts fresh after restart.
A previously observed foreign claim still blocks until its token has stayed unchanged for the job timeout plus 300 seconds on this server's clock; authentication, conflict, blocked, format and unexpected failures never permit this fallback.
After a pre-run or final sync reaches the remote, record merging refreshes foreign claims, including jobs this server has never tried. An unchanged token keeps its first-seen time; missing claims and claims now held by this server are forgotten. An unreachable list preserves the remembered claims and the run's outcome, and starts the outage clock only when flagged as an outage. Claims made after the last successful refresh cannot be known while offline.
Skipped runs never enter run history. The scheduler logs a skip once per job, reason and holder
until that job runs without a skip; then the same holder is logged again on a later skip.
Skipped trigger inputs stay in the scheduler's in-memory queue, deduplicated and bounded to
1,000 URIs per job, with earlier inputs kept first. Later changes merge into that queue. A later
tick retries even without a schedule or before the next interval, subject to the daily spend limit;
a skip never immediately dispatches queued inputs. `admin job_status.waiting_reason` names the
holder or unreachable sync point, including before the first recorded run, and clears when execution
starts. `found` still means a recorded run exists; waiting adds no stored data or vault format.

The default claim store coordinates processes through `refs/a2kay/claims/<job>` on the vault
branch's upstream remote. Each claim is a parentless empty commit carrying the job, holder and a
unique nonce; its SHA is the token. Creation requires an absent ref; renewal, takeover and deletion
use a lease on the observed SHA. A refused take re-reads the remote holder. Claim refs never merge
into the vault branch and add no vault files or format. Without a repository or upstream remote,
or with `A2KAY_HISTORY_REMOTE=off`, claims stay local. Git operations run off the event loop with
15-second subprocess timeouts. The router injects history's remote lock to serialize claim and sync
traffic without coupling the service slices. An unreachable release keeps the claim and preserves the job result.
The in-memory store remains available for tests.

```
Vault ─ the .md corpus; the single source of truth
  └─ Entity ─ the domain object as agent/user sees it        path = identity
       ├─ Type ─ the entity's OKF classifier                 wire/frontmatter key: type
       │    └─ EntityType ─ the ontology *definition* of a Type
       ├─ Field ─ a typed frontmatter slot on an entity      FieldSpec
       └─ Relation ─ a *declared* ontology arc to another Type   RelationSpec (design-time)
  ⇩ projected into
  Graph ─ a derived, rebuildable index (a *Store*)
       ├─ Node ─ an Entity's projection into the graph       Node (runtime)
       └─ Edge ─ a Relation *materialized*                    Edge (runtime)
            │      edge_type = the KIND of claim (a relation name,
            │                   contained_in, a field name, or mention)
            │      origin    = how it was MADE (wikilink, frontmatter_ref, contained_in, derived)
            │      key       = what it names, as resolution compares it; target empty = waiting
            ├─ ref ─ a frontmatter reference, pre-resolution
            ├─ mention ─ a [[...]] in body prose
            └─ backlink ─ an inbound Edge, seen from the target
  Validation
       ├─ Check ─ the *rule* identifier                       CheckName
       └─ Finding ─ a Check's *result*                        Finding / SchemaFinding
            └─ Violation ─ a new, gate-blocking Finding        GateViolation
```

---

## Core concepts

### Vault
The user's corpus of Markdown files and the root A2K governs. The single source of truth; everything
else is derived from it. Canonical: **vault** (never "kb", "repo", or "store" for this concept).
A folder is a vault when it holds `.a2kay/plugin.yml`; only `a2kay init` writes one, and every other
command refuses a folder without it. Code: `vault_root`, `VaultLayout`, `is_vault`, `init_vault`,
`validate_vault`, `trust_vault`.

**Embedding coverage.** How much of the search index has a vector: `search.coverage` on `/healthz` (`total`, `embedded`,
`pending`, `skipped` by `embed_skip`, `percent`, the background `pass`, `batch_in_flight`, `last_query`) and one line in
`a2kay status`; a find says only `semantic` (`off`, `partial`). The `pass` is `restoring` while cached vectors go back in
bulk (no model), then `embedding`. Code: `Coverage`, `SearchStore.coverage`, `search.warm.status`.

**Find stage line.** One INFO line per find on the `a2kay.startup` logger, `find: stages embed_ms= fts_ms= vector_ms= fuse_ms= graph_ms=
rerank1_docs= rerank1_ms= rerank2_docs= rerank2_ms= enrich_ms= other_ms= total_ms=`: where the time went; `other_ms` is what no stage
claims. Never in the reply. Code: `search/stages.py`; see `docs/shared-server.md`.

**Keep-warm.** While idle (120 s with no find; `A2KAY_KEEP_WARM` changes or stops it), the search-warm service touches what a find
reads (query embedding, one short pair per reranker, the vector scan, a keyword read) so the OS keeps it resident. Code: `search.warm.touch`.

**Vault format.** One integer, `VAULT_FORMAT` (`a2kay.core.vault.vault_format`), names the on-disk shape this a2kay reads; the
vault records the one it is in at `.a2kay/vault-format.yml` (`format: N`). `a2kay init` writes it for a new vault, `a2kay migrate`
as its last step. A vault in a newer format is neither served nor synced (a sync that would pull one stops before it writes, with an
alert: update a2kay and restart); an older or unrecorded one is not served (run `a2kay migrate`). A migration step that changes the
on-disk shape bumps `VAULT_FORMAT` in the same change (ADR 0051). `a2kay status` and `admin health` show both numbers.

**Migration.** `a2kay init` only makes a vault; core carries no compatibility with retired shapes. An older
vault is brought up to date by `a2kay migrate [--dry-run]`, which lives in the isolated package `a2kay_migrations`
(same distribution; core never imports it, an import-linter contract holds that). `migrate` renames the retired
marker, converts old kinds, fields and fields, and brings the vault's copies of **shipped kind files** (`.a2kay/ontology/<kind>.yml`
that a2kay ships) up to date. Files are compared as parsed YAML, so formatting differences are not stale. A copy
the vault has not edited, which `.a2kay/shipped-kinds.yml` (the **shipped-kind ledger**: the digest of the
shipped file each copy last equalled) tells, is refreshed; an edited copy, or one older than the ledger, is
reported with where it differs and kept, unless `--refresh-ontology [kind ...]` names it. A kind only the vault
has is never touched. `migrate --dry-run` reports each refresh. The stubs `.a2kay/constitution.md` and `.a2kay/prompt.md`
follow the same ledger, but are the owner's once edited: an edited one is left, and reported only when it still teaches a
removed concept (naming it); `--refresh-ontology prompt` replaces the prompt, a bare `--refresh-ontology` never does.

**Constitution.** The judgement rules an agent reads before it writes, in three layers sent in this order: a2kay's
own (**engine rules**, `engine_constitution: false` switches them off), the installed plugins' (**plugin rules**:
the kernel's brief and scoped rules, read from the installed a2kay, never copied into a vault) and the vault's own
(**vault rules**, `.a2kay/constitution.md`: only the owner's, a stub at init, may be absent) (ADR 0056). A `## global`
section binds every entity; a `## <field>` section reaches every kind that declares the field. `migrate` (format 5)
strips from the vault's file every rule that is the text of a kernel constitution a2kay shipped.

A vault's own settings live in `.a2kay/config.yml`. `root: project/<slug>` names the vault's **root
project**: a repo vault holds exactly that one project (it carries the description and the one-off
facts), and a kind that lives under a project, created without a parent, goes under it.
`embed_skip: [kind, ...]` lists kinds whose notes are never embedded (read at start; restart to change): a skipped
kind stays searchable by keyword, does not hold `semantic` at `partial`, and keeps its cached vectors, so
un-skipping it is free. A name that is no declared kind is logged at start, not ignored.
Code: `VaultConfig`, `read_vault_config` (`core/vault/vault_config.py`).

### Entity
The domain object as the agent and user see it: one addressable note, identified by its **path**
(path-as-identity, ADR 0032). Canonical: **entity**. Code: `Entity` (`core/entity.py`), `EntityURI`,
`EntityRead`, the `entity` router. An entity is *projected* into the graph as a [Node](#node) — same
object, different layer; do not use "node" on the public/entity surface or "entity" inside the graph
internals.

`Entity` is the **frozen model that crosses a layer** (ADR 0036, entity-is-fields-and-meta):
`type · id · parent · fields · body · meta`. `parent` is the address of the entity it is placed
under, derived from where it is stored. `title` is a property over `fields`, never a second copy.

**Writing rules** (each a [write rule](#write-rule); each refusal names its fix, and none is on the first screen: ADR 0068): a title is plain
text, no link markup (`title_markup`); link as `[[type/id|label]]`, never a file path (`path_link`); a
label is one of the target's names — its title, an alias or its handle — never its kind (`|observation`),
status (`|refused`) or evidence (`|WBS`), so a short name goes in the target's `aliases`
(`link_label_mismatch`); a value for a declared field goes in that field, never in `extra`
(`known_key_in_extra`); a kind that expects a body gets one ([body policy](#body-policy)); an id fits
its kind (`invalid_id`); one title per kind under a parent (`duplicate_entity`): `find` before creating.

### fields
**The author's data on an entity**, title included — everything a person or agent writes about it.
Code: `Entity.fields`. An open mapping, never validated on read, which is what keeps reads total;
checks run where values are used. Never holds a [server-owned key](#server-owned-key).

### meta
**What the server knows about an entity that is not the author's data.** Code: `Entity.meta`
(`Meta`): `uri`, `version`, `created`, `updated`, `attachments`, `aspects`. Built by the store
alone. `None` only before the entity is first written. A `created` that does not parse is `None`;
the raw value stays in the file. The index keeps each attachment's sha256 as the computed field
`attachment_sha256`, on every kind: `find(where={"attachment_sha256": …})` finds what holds a file, and
`find(fields=["attachment_sha256"])` lists the hashes, so a job tells files on file from new ones without a read each.

### server-owned key
**A key the server writes and an author never does**: `type`, `id`, `parent`, `created`, `updated`,
`attachments`, `aspects`. Code: `core.entity.SERVER_OWNED`. In a file they sit
in frontmatter; on the entity they are its own attributes or [meta](#meta). A write naming one as a
field is refused (`server_owned_key`), and a kind may not declare one as a field. A `parent:` key in
a file repeats the placement and leaves the file on its next write.

### body policy
**What a kind's body is for** (`body:` on the kind): `expected` (refused empty), `none` (refused
written) or `optional`. A kind says when an
expected body may stay empty on the condition that names the state: `{when: {status: refused},
require: [refused_because], body: optional}` (ADR 0052). Code: `EntityType.body_policy`,
`Condition.body`, check `body_policy`.

### body file
A body a write reads from a file instead of the call: `create`/`update` take
`body_file={local_file, strip_front_matter}` and return `body_sha256`, the hash of the body as stored. The
file is read under the attach guard (ADR 0058): only on a same-host server, only from the vault and the
attach folders, UTF-8 text up to 2 MiB. _Avoid_: "upload" (nothing crosses the wire but the path).

### guidance
**How an entity of a kind is usually written** — a decision's Y-statement, a project's
sections. Code: `EntityType.guidance`, returned by `intro(kinds=[…], purpose="write")` and `ontology.describe`, never
written into an entity. A kind has no template (kinds-without-templates): advice is its guidance, a starting
value is a field's `default`, which the graph records when the entity leaves the field out.

### Type
An entity's **OKF classifier** — what kind of thing it is (`project`, `research`, `person`, …).
This is A2K's single required classifier and follows OKF's canonical spelling. Canonical: **type** in
every *data* context — frontmatter, wire, DB `node` column, and model fields. As a **function
parameter or local** it takes the trailing-underscore quirk **`type_`** (PEP 8, exactly as the `list_`
verb) because there `type` would shadow the builtin — see [Contexts](#contexts). Same concept, quirked
only where the language forces it, never a distinct name. **No other spelling of the entity classifier
exists** — not `entity_type`, not `kind`, not `schema`. (The sole exception is the upstream a2kit
a2effect `kind` on error classes, which is a different vocabulary A2K does not own; see
[effect category](#effect-category).)

### id
An entity's **identity value** within its type — the numeric or slug fragment that, with the [path](#entity),
addresses it (`85`, `P136`). Unique per kind in the vault; every kind declares what its id is
(`id: {type: number|slug|date|instant|given}`, ADR 0050). Canonical: **id** in every data context (frontmatter, wire, DB column,
model field); **`id_`** as a Python parameter or local (builtin quirk, per [Contexts](#contexts)).
Never `entity_id`. A *qualified* id (another node's) keeps its prefix: `parent_id`, `source`/`target`
URIs. Distinct from [name](#naming-conventions-identity-vs-display-vs-surface) (a type/field's machine
identity) and [title](#naming-conventions-identity-vs-display-vs-surface) (an entity's display string).

### EntityType
The **ontology definition of a Type**: its file pattern, fields, relations, shape, and trigger. One
`EntityType` *is* one Type's schema. The "where" half of it has its own name —
[VaultPlacement](#vaultplacement) — reached as `schema.placement`. Canonical class: **`EntityType`**. When code holds such an object
in a local it may be called `schema` (an `EntityType` object) — distinct from `type` (the classifier
value; `type_` as a Python param) and from the [meta-schema](#meta-schema) (the JSON Schema that
validates a type *definition*). These three — `EntityType` / `type` / `meta_schema` — are a deliberate
three-way distinction, never a synonym set.

### UI model
The ontology **as the owner's web UI reads it** (ADR 0082): every kind with its fields, where each link points, its time and
summary fields, the kinds that may live under it, and the fields of other kinds that link to it. Read with the `api`-only
verb `ontology_ui` (never MCP); code: `UiModel`, `UiKind`, `UiField`. A projection for one reader, not an
[EntityType](#entitytype) and not `describe`. The UI draws every kind from it, so no UI script names a kind.

### Field
A typed frontmatter slot declared on an [EntityType](#entitytype). Canonical: **field** (never
"attribute" or "property" as a domain term). Code: `FieldSpec`, `FieldDescription`.

### set (field)
A field whose members have no order and no duplicates: `set[string]`, `set[link[…]]`,
`set[<inline kind>]`. An update changes it member by member with `add` and `remove`, never by
resending it in `fields`, which is refused. A `list[…]` keeps its order and is replaced whole.

### Relation
A **declared** ontology arc from one Type to another (design-time intent). Canonical: **relation**.
Code: `RelationSpec`, `RelationDescription`, `required_relations` / `allowed_relations`. A relation is
*materialized* at runtime as an [Edge](#edge). In both plugins every relation is a folder child a
kind may hold (project → decision); a link written in frontmatter is a [link field](#link-field).

---

## Graph layer (derived)

The **Graph** is a rebuildable index projected from the Vault — a *Store* (see [Store](#store)),
never the source of truth. Losing it is never data loss; it re-derives from the `.md` files.

### Node
An [Entity](#entity)'s projection into the Graph. Canonical: **node**. Code: `Node`, the `node` table,
`node_count`. Same object as the entity; "node" is the graph-layer name for it.

### Edge
A [Relation](#relation) **materialized** in the graph — an actual arc between two nodes. Canonical:
**edge**. Code: `Edge`, the `edge` table, `WalkEdge`, `edge_type`.

### file stamp
**A file's size and modified time, as they were just before a2kay last read it.** The graph keeps
one per indexed file, so a catch-up (start, sync merge, watcher burst) opens only the files whose
stamp moved instead of parsing all of them. Code: `FileStamp`, `stamp_of`, the `file_stamp` table,
`ReconcileReport.restamped`.

### edge_type
The **edge classifier** — the KIND of claim an edge makes: the name of the field or
relation that declares it (`employer`, `evidence`, `statements`), `contained_in` for folder
nesting, or [`mention`](#mention) for a body link. How the edge was *made* is the separate
[`origin`](#origin) axis, so `wikilink` is never an `edge_type`. Canonical:
**`edge_type`**. This is a *different axis* from [Type](#type) (which classifies entities), but it is
still a classifier and so uses the same word: in A2K, **every classifier is a `type`**. There is no
`edge_kind`.

### ref
Two uses, one word. **On the wire** (mcp-wire-v2): an entity's address, `type/id`
(`project/85`) — what every MCP result names an entity by and what `read`, `update`, `delete`
and `attachment` take as `ref`; see [the agent wire](#the-agent-wire-mcp-wire-v2). **In the
graph**: a frontmatter reference to another entity, before it is resolved to a URI. Code:
`frontmatter_ref`, `BrokenRef`. A graph ref is one origin of an [Edge](#edge).

### mention
A `[[...]]` link written in body prose. Canonical: **mention**. Code: `edge_type="mention"`.
An [Edge](#edge), but a weaker claim than a declared relation — prose naming something,
not the schema asserting it — so it never blocks the gate. A dangling one is reported by
`validate_vault` and `graph.broken_refs()`, never refused.

### wikilink
The `[[anchor|name]]` *spelling*, wherever it appears — body prose or a frontmatter value.
Canonical: **wikilink**. Code: `any_markdown.WIKILINK_RE`, `origin="wikilink"`. Note this is an axis of its own: a frontmatter `about` authored as
`[[project/136]]` is a relation (`edge_type="about"`) spelled as a wikilink
(`origin="wikilink"`). `wikilink` is never an `edge_type`.

### origin
**How an edge was made**, set once and never changed (edge-lifecycle): `wikilink` (written
`[[x]]`), `frontmatter_ref` (a bare name in a declared field), `contained_in` (the folder path)
or `derived` (an owner's own inline item). Whether the edge has found its target is a separate
fact: its `target_uri` is empty while it waits. Code: `graph.store.Origin`.

### resolution key
**What a reference names, in the form it is matched in** (edge-lifecycle): a `type/id` anchor
canonicalized (`person/012` → `person/12`), an all-digit id unpadded (`085` → `85`), anything else
literal. The same function gives every key a node answers to — its `type/id`, id, title,
aliases and legal name (`node_key`) — so binding a reference and unbinding it when a target
changes cannot disagree. Code: `core.uri.resolution_key`, `node_keys`.

### backlink
An inbound [Edge](#edge), viewed from its target. A *view*, not a stored kind. Canonical: **backlink**.
Code: the `backlinks` verb.

---

## Validation

### Check
The **identifier of a validation rule** (e.g. `id_written_twice`, `type_mismatch`,
`composition_unknown_type`). Canonical: **check**. Code: `CheckName`, the `check` field.

### write rule
**A rule checked before data enters the vault**, refused with its fix (ADR 0052). Every rule a2kay
holds an entity to is one: a2kay cannot write what breaks its own rules. A warning survives only
where the advice is truly optional (a [waiting link](#waiting-link), `duplicate_body`), and a write
returns every one in its result. Code: `ValidationService.validate_entity`, `content_checks`.

### Doctor
The command that **lints every file in the vault with the rules a write applies** — for data that
arrived without a write: a hand edit, a pull, a migration — and reports what a create or update would
have refused or warned about, plus the cross-entity findings one write cannot see whole and files that
do not parse. Canonical: **doctor**. Code: `a2kay doctor`, the `graph.doctor` verb.

### Finding
A [Check](#check)'s **result** on one entity. Canonical: **`Finding`** (`check` + `reason`). Severity
is carried by which bucket the finding lands in on a `ValidationResult` — `warnings` (warn-severity)
or `errors` (block-severity) — not by a separate class. A finding is data, describing an observed
problem. Do **not** confuse it with a raised [typed error](#typed-error): a `Finding` is never thrown.
Schema-level findings (problems with an [EntityType](#entitytype) rather than an entity) are
`SchemaFinding`.

### Violation
A **new, gate-blocking [Finding](#finding)** raised at the sync gate — a finding that is both
block-severity and newly introduced by the change under evaluation. Canonical: **`GateViolation`**. It
is a graded member of the Finding family, not a separate concept; the distinct name marks "new + gate-
blocking", the thing that fails a sync.

### reason
The **machine-readable subtype** of a finding or error (`details["reason"]`, `Finding.reason`).
Distinct from the human message. Canonical: **reason**.

---

## Errors (the raised taxonomy)

### typed error
A **raised exception** in the `A2KayError` taxonomy (`NotFoundError`, `ValidationFailedError`,
`UnknownTypeError`, …), one class per [error code](#error-code). This is control flow, distinct from
a [Finding](#finding) (which is data): a write refused for its findings raises
`validation_failed`, whose `details.findings` carries them. Code: `core/typed_errors.py`.

### error code
The snake_case name of what went wrong (`not_found`, `version_conflict`, `invalid_argument`, …): a
class attribute of every concrete typed error, checked when the class is defined, and the `code` of
the wire envelope (`{code, message, hint, retryable, details, envelope_version: "2"}`). An agent or
a job branches on it alone; there is no `details.reason`. Not a [Finding](#finding)'s `check`, which
names one validation rule inside `details.findings`.

### error catalogue
The one list of error codes: per code, when it fires, the fields of its `details`, whether it is
retryable, and its [effect category](#effect-category). The consumer subset is what an agent can
receive from an entity verb; operator codes come from CLI, ontology and job verbs. Held by
`tests/architecture/test_error_catalogue.py`, which fails on a code not in it.

### effect category
The a2kit **substrate** classifier on every typed error — `input | auth | policy | infra | bug` —
exposed as the `kind` ClassVar and the `error:<kind>` audit string. This is the **one place `kind`
legitimately survives**, because it is upstream a2kit vocabulary A2K does not own and cannot rename.
It is *not* the entity [Type](#type). Canonical (upstream): **`kind` (effect category)**. It picks
the CLI exit code and HTTP status; since envelope v2 it is not on the wire — the
[error code](#error-code) is.

---

## Storage & registry

### Store
The module that **owns one category of persistence**. Canonical suffix: **`*Store`**. Distinct from
[Vault](#vault) (the corpus itself) and from "repo" (the git sense).

Two kinds, and the difference matters:

- **Derived sidecars**, rebuildable from the Vault and never the source of truth: `GraphStore`,
  `SearchStore`, `AuditStore`, `TrustStore`.
- **Owners of source files**, which are the only writer for their category: `EntityStore` (entity
  markdown and attachments), `OntologyStore` (type YAML), `FeedbackStore` (feedback markdown).

This entry used to define a Store as derived-only. That was never true of `OntologyStore`, which
writes the type definitions it serves.

### write scope
The **one critical section every vault write runs in** (`core/writes/write_scope.py`). It serializes
writers on the process-wide write guard and collects every path a write touches; when the
outermost scope exits, exactly those paths become one commit. A verb that calls another verb, or a
batch of writes, commits once. ADR 0040.

### history
The vault's git history, **owned by the server** (`services/history/commits.py`). Every write is a commit
whose trailers name the entity (`A2kay-Entity`), who wrote it (`A2kay-Principal`) and the audit
trace (`A2kay-Trace`). Recovery and, later, restore read it back by those trailers. The agent never
sees git. ADR 0040.

### external edit
A change **made outside a2kay** — in Obsidian or any editor — that the watcher notices, reconciles
and commits as one "external edit" with principal `fs`.

### workspace sweep
The **daily commit of everything else** in the vault: files no verb and no hand edit of an entity
touched. Untracked files over 1 MiB and files that look like secrets are left out and reported.

### sync
The server **bringing the vault and its remote into step**: fetch, commit any hand edit still
waiting, merge the remote branch (a fast-forward, or a merge commit by principal `sync`), re-index
what arrived, push. It runs at start, every ~10 minutes, after a rejected push, and on `a2kay sync`
or the menu bar's "Sync now". Never an agent tool. ADR 0040.

The machine-local history status keeps the last ten failed sync attempts and a lifetime count,
including transfer refusals and merge failures. Each entry has its time, category and a reason
built only from known error phrases; it never copies git stderr or record names. Status updates
and server restarts retain these entries. Reporting a standing merge lock adds no failure.

A writable server records its record merge setting in the clone's git directory. An unswitched
standalone sync refuses with `blocked` while that marker is present, before clearing locks or
contacting the remote. Start the server or set `A2KAY_SYNC_MERGE=records` to sync; starting the
server with the switch off removes the marker. Login item installation carries an explicit
setting from the environment, otherwise retaining the installed item's value.

A push or fetch is stopped only after ten minutes without progress over HTTP, or after an hour in all. The first background history sync allows 60 seconds for its fetch without delaying server readiness; quick sync keeps its short limit. After sync or a delayed push, failed or not, writable tracked history packs accumulated loose objects regardless
of `A2KAY_SYNC_MERGE`. Above 1,000 loose objects it packs batches of up to 1,000 for up to about 30
seconds, holding the vault's git write lock for one batch at a time (`git pack-objects`, then
`git prune-packed`; nothing is dropped, unreachable objects included). Conflict locks and merges in
progress prevent it; read-only, history-off and untracked vaults skip it. A slow or failed batch
logs once and leaves the sync result unchanged; after a timeout the next pass uses half the batch.

Opt-in record sync (`A2KAY_SYNC_MERGE=records`) plans from base, published and late file contents
and their writers before changing the checkout. A result equal to either side keeps that side's
bytes; mixed fields use the published document's comment-preserving writer. Only a clash that drops
a person's edit becomes an ask; those bytes are journaled before advancement. Dropped job results
and their job-only follow-ups are discarded silently, including paid results. A job runs again if
it still has work. Successful model answers remain in the local runs database: the same job,
provider, model and prompt reuse the saved answer without another paid attempt; changed inputs
or an explicitly rejected answer need a new attempt. Writer metadata compares each commit to its
first parent; sync merges add no authorship. Clashing plain files, records with unknown writers or
non-text contents, links to deleted records, inconsistent attachment bytes, edited follow-ups of
dropped jobs and records that cannot safely be renumbered keep the published version and preserve
the complete other version in an ask. Both versions of conflicting attachments are retained. These
questions do not prevent unrelated records from syncing. A merged record that breaks its kind's
rules keeps the newest whole side and asks about the other. Settings or ontology changed on both
sides may still require an owner lock. Concurrent new records combine one-sided fields and body
sections, keeping fuller containing text. Published values win clashes; job-only clashes never ask,
while person clashes preserve the other complete record in a question. New plain files keep the
published contents and ask only for dropped person content. Concurrent creation never locks.

Record sync reads the union of paths changed from the common ancestor on either side, through
one binary-safe `git cat-file --batch` reader shared with writer-history reads. It writes only
resolutions that differ from Git's provisional merge or resolve conflicts. Whole-vault tree listings
reserve identities and paths, including unchanged records, before renumbering; unambiguous `{id}`
placements supply identity without reading content. Ambiguous or frontmatter-dependent identities
still require content. One Git grep across the three revisions finds attachment declarations and,
when records disappear or new late records may be dropped, possible link holders. Those holders,
attachment owners and bytes, and children of moved containers join the sparse inputs. Tree listings,
path/identity scans and grep remain O(vault); attachment checks remain O(declared attachment bytes).
The sparse record merge and resolution writes scale with affected records.

### CLI endpoint
The running server's **door for the `a2kay` command**: every verb, operator ones included, on a
loopback port whose URL the server writes to `cli.url`, opened by no token: Host/Origin protection
refuses a name or browser origin the server does not answer to. While a server owns the vault, `a2kay <router> <verb>` runs the
verb there instead of opening the vault, so a CLI write needs no restart. Calls through it are by
principal `cli`. ADR 0044; spec serve-single-owner.

### readiness stage
**What a starting server is still waiting for** before it can serve: ownership, cloning the vault, pulling
models, importing the model libraries (`imports`), indexing, or a conflict lock. `/healthz` names the stage and its progress, and answers
503 until none is left. Distinct from [Doctor](#doctor), which judges the vault's content, not
whether the server is up. ADR 0066.

HTTP startup waits up to 10 seconds for the previous server to release the vault's owner lock,
before fetching, migrating or opening stores. A restart continues by itself once the lock is released;
a healthy owner that keeps the lock causes an `owner_conflict` refusal when the wait expires.
The startup lock remains held until the server's stores have closed, including on failure or cancellation.

### conflict lock
While a merge of the remote **waits on a person**, the knowledge base is locked: every verb refuses
(reads too — the files hold conflict markers), history commits nothing and nothing is pushed. The
lock is git's own merge in progress, so it survives a restart. The owner fixes the markers in the
vault folder and runs `a2kay sync`. ADR 0040.

Record sync keeps its owner lock in the git directory as `record-merge-owner`, without conflict
markers in vault files. The owner reconciles the sides and runs `a2kay sync` to retry the plan.

With record sync enabled, explicit, startup and periodic sync recover an untouched older git merge
from HEAD and MERGE_HEAD. Git's AUTO_MERGE tree proves the conflict files are still its original
output. Hand edits or staged resolutions keep the lock with a reason; unrelated uncommitted edits
survive untouched. A durable recovery journal retains the old index and overwritten files until
the prepared merge advances HEAD. Interrupted advancement restores the old lock on the next sync;
an already advanced merge completes cleanup. Settings needing the owner keep the old merge locked.

### a2kay skill
An instruction set an agent loads by name, stored as a `skill` entity (ADR 0091). Its id is its name (at most 64
characters); its description (at most 200) says what it does and when to use it; `requires` names what it needs from the
client. Loaded with `read`, never the client's own Skill tool. Its supporting files are text attachments a2kay never runs.
_Avoid_: plugin skill (a marketplace skill the client loads itself).

### git LFS
How a2kay **commits binary attachments**: git stores a small pointer file and the bytes go to
the remote's LFS storage. Every file in an attachment folder goes through it except the
text-named ones. The server configures it in the vault's own repository and moves the objects
itself. ADR 0041.

### text-named
An attachment **whose extension is a text one** (`core/vault/attachments.TEXT_EXTENSIONS`: `md`,
`txt`, `csv`, `json`, `yaml`, …). Committed as ordinary git content; its bytes must hold no NUL
in the first 8 KiB (`attachment_binary_as_text`). Every other attachment goes through git LFS.

### secret file
A file **that holds a credential by what it is**, named by `core/secret_names.SECRET_NAME_PATTERNS`
(`.env`, `*.pem`, `id_rsa`, `credentials.json`, …). Never in the vault or its history: a verb
refuses the name before writing (`secret_file_name`); one placed by hand is left uncommitted. A
name that only mentions a secret (`token-costs.md`) is not one.

### derived file
A file **a2kay wrote as a view of something else**, such as a legacy `*.distilled.md` overlay.
Owner-profile and intro regeneration are retired (ADR 0037); discovery reads the authored profile,
which can point to the owner person, rather than substituting a generated summary.
Canonical: **derived**. Three properties travel together and all three are load-bearing: it is
indexer-skipped, **event-free**, and never synced. Event-free is the one that keeps getting lost —
publish a change for a regenerating job's own output and its trigger fires it again, on itself.
Code: `core/vault/vault_paths.is_derived`, `derived_sibling`.

Distinct from a [projection file](#projection-file), which a2kay writes too but which is synced and
indexed. Distinct from **archived** (`Archive/` at the vault root): retained in the working tree and in git,
excluded from every derived index, and the user's content rather than a2kay's. Distinct again from
a2kay's **config tree** (`.a2kay/`), which is never vault content. Code: `is_archived`, `is_config`,
and `is_indexable` for the walk all three compose into.

### projection file
**The Markdown mirror of one attachment**, written by the server beside it as `{name}.md` in the
same attachments folder (ADR 0054): a PDF with its tables, a deck, a docx, an xlsx, an html page.
Canonical: **projection**. Per attachment and blind to the entity's kind: whatever holds the file
(a doc, a source, a conversation, an inbox item), a format a converter reads (`vaultfiles/projection.converts`)
is projected; a text attachment reads as itself and has none; a binary nothing reads records
`status: none`. The manifest entry carries `projection: {status, file, engine, fidelity}`; status
`pending` until the `project-attachment` job writes it (`write_projection`, spoke-only, event-free).
Unlike a [derived file](#derived-file) it is **committed and synced** (another machine reads the deck
without a converter) and **indexed** under its entity's uri; like one it is server-written and
event-free, and no attachment may take its name. Read with `attachment(ref, name, format="text")`, in
line windows. Never the body: the body is what we say about the file. Code: `AttachmentProjection`,
`core/vault/attachments.projection_name`.

### declared location
Where a type's entities live is stated **once**, by that type's `file_pattern`, and resolved from the
ontology — never spelled in code. Code: `services/ontology_store.declared_path`, `profile_kernel_path`,
`inbox_dir_path`. A vault whose plugin registers no `profile` kind still has an identity kernel, so a
single fallback exists (`PROFILE_KERNEL_FALLBACK`, `core.inbox.INBOX_DIR`) and lives in one module.
`tests/services/files/test_declared_locations.py` fails any module that spells one instead of asking.

### VaultPlacement
**Where one type's entities live**, as a thing rather than a pattern string. Code: `VaultPlacement`
(`core/vault_placement.py`), reached as `schema.placement`. Answers `path_for` (placeholders → a
vault-relative path), `match` (a path → the placeholders it filled, or `None`), `needs_parent`,
`mints_numeric_id`, `is_container`, `directory_hint`.

It exists because those questions used to be asked in terms of a pattern's *spelling*: fifteen call
sites in eight modules paired `schema.file_pattern` with `core.files.file_pattern` by hand, and two of them
wrote `"{parent_path}" in schema.file_pattern` — a substring test standing in for "does this type nest
under a parent". A caller holding a placement imports no resolver.

It holds no vault root and touches no filesystem; every path it returns is vault-relative. Adding a
real directory and the index is the [file storage](#file-storage)'s job (`services/files/placement.py`).

**The ontology file format is unchanged.** `file_pattern` and `shape` remain authored keys on
`EntityType`, which *is* the `.yml`; `placement` derives from them.

### Retrieval
The **metadata read path** — every question the derived indexes already hold, answered without
opening a document. Code: `Retrieval` (`services/search/retrieval/`). Backs `graph.query`,
`graph.broken_refs` and `search`. It also backed `entity.list` until that verb was deleted
for being a narrower spelling of `graph.query` over the same index rows.

It holds the [GraphStore](#store) and SearchStore and **no vault root**: a module with no path cannot
read a file by accident, which is what makes the split from [EntityStore](#entitystore) real rather
than a naming convention. Fuzzy matching lives here and only here — the resolver layer stays exact-id
(ADR 0006, ADR 0030), so a suggestion is something a human reads, never something a2kay binds on.

### EntityStore
The **repository over the vault's entity files** — every document read and every write, and the only
module that holds a `Path` for an entity. Code: `EntityStore` (the Protocol), `VaultEntityStore`,
`MemoryEntityStore`.

Above it, an entity is addressed by [EntityURI](#entityuri) alone and a parent by its address; the
interface takes no path, slug or pattern placeholder. `locate` is the one path on it, kept only while
the wire still reports one. A create takes fields and the file name renders from the entity (the
title's slug for a numbered kind, the id for a slug-named one). A write names the keys it changes
(`fields` / `add` / `remove` / `body`) rather than assembling a mapping, so no caller can truncate a file; a write
that changes nothing writes nothing and reports `changed=False`. The attachment manifest and an
attachment's [projection](#projection-file) have their own writes.

### file storage
**The store that keeps entities as markdown files**, and the only code that knows how an entity looks
on disk (ADR 0036). Code: `a2kay.services.files`. It works in two directions:

- **render** — an entity → its folder, file name, zero-padding, and the
  frontmatter written for it;
- **parse** — a file → which entity it is (type, id, uri), by one rule for every reader.

The domain entity is `type · id · parent · fields · body`; none of the above is domain data. A kind's
`file_pattern` and `shape` stay in its ontology file as that kind's storage configuration, and only
the file storage reads them. Code that walks the vault (indexer, search, sync, reconciler, validation)
asks the file storage what each file is instead of matching patterns itself.

The id is written **once**: in the name when the pattern has an `{id}` slot, otherwise in frontmatter.
`type:` is the exception and stays in frontmatter too, because readers outside a2kay know a file's kind
only through it.

### core kind
**A kind the engine itself depends on by name**, so every vault has it (ADR 0037). Packaged with
a2kay (`a2kay.bootstrap.core`), registered on every vault whatever plugin was installed, overridable
by the vault's own definition, and never deletable (`delete_type` refuses with `core_kind`). Today:
`profile`, the identity kernel, and [`ask`](#ask). Code: `CORE_KINDS`. `statement` was one until the evidence
matcher became the kernel-plugin `match-evidence` job (a2kay-dhl.4). Not a core kind: a kind only a bundled job
needs — the job declares it instead (`__a2kay_job__["kinds"]`) and is skipped while it is missing.

### link field
**A field whose values are edges** (ADR 0038): declared `link[<kind>]`, `link[any]` or
`list[link[…]]`. Each value is a [Link](#link). The agent writes one as `type/id` or a name
(`[[…]]` and a read's `{ref, title}` are accepted too); the write resolves it among the kinds
the field takes. A value that cannot be read as a link is refused (`link_format`), a target of
a kind the field does not take is refused (`link_target`), a name several entities answer
to is refused with its candidates (`ambiguous_ref`), and one that can never bind — no such kind, an
id that is no id of its kind — is refused (`link_not_found`). One that names an entity not created
yet is a [waiting link](#waiting-link). The edge is named after the field. Every
kind inherits three from `base`, each `list[link[any]]`: `about` (what it is about or serves),
`related` (see also, no direction) and `derived_from` (where it came from). Code:
`FieldSpec.link_target`.

### Link
**A link field's value as the domain holds it** (links-as-values): a target (`ref`, an entity
address, or none) and a display text. Wikilink syntax is its stored form only — the file
storage parses and renders it, and validation, the indexer and the write path take `Link`. A
read shows it as `{ref, title}`: `ref` is the target the graph binds now (null while it waits),
`title` that target's current title, else the text as written. Code: `core.link.Link`.

### anchored link
**A link stored on its target's `type/id`**: `[[org/85|Acme]]` on disk. A rename, a move or
a namesake cannot change what it points at; the display text is kept current by
`admin.resync_link_names`. A link the agent names unambiguously is stored anchored; a
name-only link already in a file is anchored only when a2kay writes that entity. _Avoid_:
canonical link (that is the [wikilink](#wikilink) spelling's name for the same form in prose).

### waiting link
**A link field value naming an entity not created yet**: a name stored as written (`[[Fabrikam]]`)
or a `type/id` stored as its anchor (`[[decision/2]]`); its edge has no target, and it binds when the
entity appears. A forward reference is how notes get written, so a waiting link is never refused; the
write returns an `unbound_link` warning naming the nearest entities (ADR 0052). Its read is
`{ref: null, title}`. A body `[[link]]` is a [mention](#mention) and must bind now: the vault holds no
broken mention.

### inline kind
**A kind whose instances live inside another entity's frontmatter**, never in a file of
their own (ADR 0038): `storage: inline`, plus a `key` field that titles each item and, when
the item has no `id`, gives it its identity. A field of another kind holds them as
`list[<inline kind>]`; each item is indexed as a node owned by that entity. Code:
`InlineKind`, `OntologyStore.inline_kinds`. No shipped plugin declares one; a vault or a plugin may (the tests use a fixture).

### inbox
**Anything that arrived unclassified and waits to be triaged** — a file from the Import queue, a
dictated idea, an inbox note — at `Inbox/{id}-{slug}.md` (ontology-v2; replaced `dropped_file`). It
must leave: `absorbed` into a real entity (`absorbed_into`), `parked` for later, `triaged`, or
`dropped`. The `adopt-inbox` job makes one per dropped file without an ask. The item itself waits on Triage
(`ui.queue: {status: status, waiting: open}`, timed by `arrived_at`); the owner triages it directly (ADR 0102).
_Avoid_: inbox file, dropped file.

### ask
**A question from the system to the owner** — a core kind, stored at `Asks/{id:03}-{slug}.md`:
`title` (the question), `about`, `options`, `answer`, `asked_by`, `payload`, and an optional `on` (its time: the day it is about). Open while it has no `answer`;
answering is an ordinary update, limited to `options` when there are any. The asker (a job, or the
engine) applies the answer and deletes the ask. Not searchable. `intro` counts open asks (only when there is one), and a tool
result names a new one once and says the open count once a session (through `a2kay bridge`, the
session the bridge names).

An open ask is a Triage queue (`ui.queue: {empty: answer}`, ADR 0086) and sits on the calendar at `on`.
Bundled jobs ask only when the answer matters and only the owner knows it (ADR 0102). Evidence matching requires a
deliberate direct link between the document and an open, unbacked assessment; shared parents, subject links, search hits,
provenance and evidence fields do not qualify. Weak call mentions remain proposed attribution rows without asks.
Old incidental asks are retired only by `a2kay migrate --retire-asks` (report only; `--apply` writes and preserves answers).
Before retirement, adoption, attribution and commitment jobs keep an unapplied answer and explain it in one body line:
`Your answer could not be applied: <reason>.` Reasons use fixed wording; exception text never enters the ask.
A changed reason replaces the previous line, preserving other prose; an identical line causes no write. A refused note
leaves the ask in place. Adoption clears an unavailable target answer for retry and adds the reason to that ask too.

Job failures use `asked_by: job-failure:<job>` with one question per error code. Titles, bodies and
payloads carry a known error code and fixed safe wording and hint; failure asks omit entity links.
The next MCP call announces that safe title, including in a fresh session. A job rewrites legacy
failure asks when it next touches them; identical safe repeats leave their versions alone.
Acknowledgement never enables work; successful work resolves unchanged earlier questions.
Full error envelopes, traces, per-item results and rewritten legacy diagnostics stay in the local
`<config home>/a2kay/<instance>/runs.sqlite`, outside the vault. The owner's CLI
`a2kay admin job_status --name <job>` reads them; HTTP job status withholds results and summarizes errors.
Unexpected spoke and write-recording failures retain their full diagnostics there too; agent-readable
logs use fixed safe wording. `read-the-call` treats a refusal containing only `duplicate_entity:title`
findings as already filed and continues with the remaining commitments.
Its scheduled sweep includes calls of any age, oldest first; an explicit `since` still narrows it.
Previously filed calls are excluded and identical model prompts reuse retained answers, including empty readings.
A positive daily attempt limit defers remaining calls until the next UTC day without a failure ask or resolving earlier failures.
Zero and invalid limits retain their configuration failure behaviour. Overdue unread calls remain covered by the stuck-work warning.
Failed attachment conversions store `conversion_failed` in projection metadata and retain converter
warnings in local job history. Reads mask legacy free-text failure reasons with that code; the fixed
`attachment_unverified` reason remains distinct.

### handle
**The number people use for an entity under its parent** — `ADR 0007`, the seventh decision of a project.
A kind with `parents:` declares `handle: {format: "ADR {n:04}", scope: parent}`; the server mints the number
per parent (the highest under that parent plus one), stores it as the integer `handle` field and shows it
formatted on `read` and `find` rows. It is a [name](#resolution), **never an identity**: links store `type/id`,
and a move to another parent mints a new handle and keeps the id. _Avoid_: position, ordinal, `{n}` as a file
pattern slot (it is gone).

### resolution
**How a name becomes an entity.** A `type/id` is exact. Any other text (a title, an alias, a handle) is read
lexically from the writer's scope outward: the entity writing, then its parent, up to the vault root. The first
level with exactly one match binds; a level with several is `ambiguous_ref` listing the candidates; a name no
level holds binds when only one entity in the vault answers to it. Code: `a2kay.core.vault.scope`. Identity is never
resolved this way. A write refuses what would make a name unsafe: a second title of a kind under one parent
(`duplicate_entity`), an alias or handle another entity under the parent answers to (`duplicate_alias`). The doctor
lists the same for files written by hand, at the severity a write enforces (a clash already in the vault is `block`
like the one a write refuses; only the alias a write adds is refused, never an unrelated write of the entity that holds
the old clash), and advises on `shadowed_name` (an alias or handle inside a scope that
hides a name outside; the inner one wins, so it is never refused).

## Kinds (the kernel plugin, ontology-v2)

The vault is an analyst's notebook: an observation is dated and attributed, even when hedged; an assessment
is our judgement and could be wrong; options, decisions, questions and experiments are what we do about it.
A call is a `conversation`, a dictation an `inbox` item; a document is ours (`doc`) or theirs (`source`).
`intro(view="constitution")` exposes the kernel brief explicitly; the overview is a bounded plugin directory (ADR 0068).
**Standing doc.** A `doc` with `status: working` that the owner profile links; `intro(view="user")` lists up to eight
(`user.standing_docs`) and, when more exist, says so (`standing_docs_total`, `complete=false`). The overview and the
connection pitch never list them (ADR 0068); the profile body stays pointers and one-line rules (`user.guide`).

Each kind has one job and names the neighbour it must not be confused with. Four layers, then lists,
inbox and containers:

```
documents   source (theirs) · conversation (people talking) · doc (ours)
happened    observation     — dated, attributed; can go stale, cannot be wrong about having happened
believed    assessment      — could be wrong
acted       option (could do) · decision (chose) · question (unknown) · experiment (test)
lists       list → list_item (declares its item fields)
inbox       inbox (must be triaged) · journal (one day)
containers  project · research · person · org
```

### source
**A document someone else wrote that we read, or a tool run** — a paper, an article, a vendor page, a file a
client handed over; or the result of a query an agent ran (`trust: low`, no author: the query in `title`, the
tool and session in `origin`; agents and jobs are strings, never entities). One per document (`url` is unique,
so a run has none); never holds our conclusions. It names its `author` (a person or org) and its `lang`; `provided_by` is who handed it over (ADR 0081).

### conversation
**People talking**: a call, a meeting, a chat thread or an email thread, its `medium` (default `call`;
the product, Telegram or Gmail, is its `channel`). Keyed by its start instant (`started_at`; a thread's
last message is `ended_at`): the occasion, not a document. Its body is **our minutes** — `## Summary`,
`## Decisions & agreements`, `## Action items`, `## Key facts`; `minutes: pending` while they are not
written. Its files are **records**: the transcript or the export is an attachment with role
`transcript` (`{id}.transcript.md`), AI notes another; `records` lists every file of it, stored or not
(an audio file is `stored: false`), with what made it (`audio`, `transcript`, `notes`, `chat`, `email`).
`participants` are the names as the invite or recorder gave them, `people` the matched persons,
`speakers` maps a label (a diarizer's, a handle, an address) to a person. The computed boolean
`unmatched_speakers` is true when a label has no person; `find(where={"unmatched_speakers": true})`
lists those conversations. It is indexed from the speaker fields, never authored. A thread exported again is the
same conversation with a newer record. What was said becomes observations that cite it. Not a
dictation (one voice, no one else: an `inbox` item), not one mail we received (a `source`): a source has
an author, a conversation has participants (ADR 0063). _Avoid_: call (as a kind), chat, thread, meeting,
voice note (as kinds).

### agent session
**One run of an agent host (Claude Code CLI, Claude Desktop, Codex) and its transcript**: the owner's turns, the
agent's turns and its tool calls. When the owner started it, it is a `conversation` with `medium: chat`, its
`channel` the host and its `thread` the host's session id; one an unattended harness started (an SDK or eval run)
is archived only. A resumed session is the same conversation, grown. _Avoid_: session alone, which is an MCP
client connection (the `bridge` session).

### split question
**The ask that stops a recording holding several calls from getting minutes** — `write-call-minutes` files an
`ask` (`asked_by: write-call-minutes:split`, `about` the conversation, options `one_call` / `split`, `payload.parts`
the suggested cut points, `on` the conversation's `started_at`) instead of minutes. Until it is answered `one_call`
(or while it is answered `split`) the conversation is skipped. `one_call` is then recorded on the conversation as
`split_decision` (optional, kept after the ask is deleted so the model is never offered the verdict again) and the
minutes are written. At most 25 split questions are open at once. Answering `split` is followed by the owner's `entity split`
verb (ADR 0087): it cuts the transcript into one conversation per call, records `split_decision: split` on every part and deletes the question.

### task
**A commitment**: what someone owes, to whom, by when. The owner files it by hand, or a reading job files it as
`proposed`; only the owner moves a task on. `assignee` is who owes it, `owed_to` who waits, `due` the day owed by,
`waiting_on` what blocks it in words. `derived_from` names the records it came from and `excerpts` hold the words
said (ADR 0075). Source trust and sensitivity carry into the task. An uncertain match to an existing task is filed as its
own proposed task, naming every similar task in its body; no match ask. The source and excerpt keep a rerun from filing
the same saying twice (ADR 0102). _Avoid_: commitment (as a kind), action item
(the retired kind).

### proposed
**A task's entry status when a job filed it**, in class `live`. It ends on the owner's first decision: any decision
that keeps the task counts as acceptance, a dismissal drops it. A job never moves a task out of it (ADR 0075).

### firmness
**How far the owing party took a task on**, ordered `unaccepted < hedged < firm`: nobody accepted it, accepted with a
reservation, accepted or assigned and not refused. It describes the world, not the owner's review; that is
[proposed](#proposed). The task holds the latest value and each saying keeps its words in an excerpt (ADR 0075).

### due_approximate
**A flag on a task: the `due` is a guess**, such as a relative date resolved from the call. Valid only when `due` is
set; absent means the date was stated (ADR 0075).

### doc
**A document we wrote, read whole** — a brief, debrief, estimate, deck, lesson, method, report. Its
`doc_type` says which. At the root when it belongs to no project. Absorbed `scoping_doc` and `note`.

### project
**An undertaking: something we set out to have.** `horizon: bounded` ends with a delivery, a build, a trip;
`ongoing` (career, home) never ends and has no done status. The test against a [research](#research): when it ends, do I
*have* something (project) or *know* something (research)? A project holds no list of its researches: each research
names the projects it serves, so the dependent side carries the link (ADR 0085, as `part_of`, `conversation.projects`
and a page's `stage` do). Its phases are `stage` entities under it (ADR 0083). _Avoid_: area.

### research
**A question and the reasoning that answers it.** The test against a project: when it ends, do I *know* something
(research) or *have* something (project)? Its findings are assessments, backed by observations and
sources. The body opens with `## Findings`, a list of what we found, each line linking its assessment;
then `## Question`, since the title may name only a topic. A research has a `horizon` like a project
and no verdict field. One `find(parent=<research>, type="assessment")` lists every assessment with its
status. A research is a root kind, never filed under a project: it names the projects it serves in `projects`
(M:N, the dependent side; ADR 0085), and `find(backlinks_of=<project>, edge=projects)` lists a project's researches.
A part lives under whoever made it and the other links to it. A topic followed for years is a research with
`horizon: ongoing`. Not a report (that is a doc). _Avoid_: topic (as a kind).

### observation
**One dated, attributed act: what someone said, did or measured**, true even if the words were wrong.
Who said it is `attributed_to`; the record it came from is `derived_from` (a conversation, source, doc, inbox item,
journal or experiment), or, when no record exists any more, `source_lost`: a short plain-text reason. Exactly
one of the two (ADR 0062); the doctor counts the `source_lost` ones as an info-level list to work down (one that names candidate records, `conversation/x`, is `source_unpicked`, listed apart: a source to pick). It passes five tests (act, task, one point, new, bears: the
kernel constitution's `## nature`). `nature` is how it was got (said, observed, measured, estimated,
simulated), never its force. Filed under the month it happened. A fact about an org is an observation
`about` it. It can go stale but cannot be wrong about having happened (ADR 0055).

### judgement's record
**A decision, question, assessment or option names where it was decided, asked or stated** in `derived_from`
(a conversation, source, doc, inbox item, journal or experiment), or says in `source_lost` why there is none; an
assessment or option may instead stand on its `evidence`, and a question on what it `blocks` or the `positions` it
weighs. Never both `derived_from` and `source_lost`. An observation follows the same rule over the two. A kind lists
its fields in `anchors`, one rule with one hint for every claim kind (ADR 0062, 0065); a write is refused and the
doctor reports the same. A statement made to an agent in a live chat is cited through the session, which the
agent files once as a `medium: chat` conversation with the owner's turns verbatim and its record marked
`produced_by: agent:<name>`; a harness-built version may later replace it by update. Nothing stops a bad agent
writing "the owner said X": the agent is always the source. When the rule does not fit what is being filed, the
agent calls `feedback`.

### excerpt
**The passage of a cited record that an observation, decision, question, assessment or option rests on:**
`{record, at, quote}` in its `excerpts`. `record` must be one of the entity's `derived_from` (refused otherwise);
`at` reads as `H:MM:SS` or `M:SS` (a recording), `#n` (a message) or `p.n` (a page), refused otherwise. Never
required: a cited conversation holding a transcript, or a source or doc with a written projection, and no excerpt
earns the warning `excerpt_missing`; a `quote` its text lacks (case and whitespace aside) earns `quote_not_found`,
at write when the text is written, else in the doctor (ADR 0065). A quote is never refused. An excerpt carries its
own `lang` and, when that is not English, a `translation`; `quote` stays in the source's language. `record` may also be
one of the entity's `evidence` or `counter_evidence` (ADR 0081).

### restates
**An observation's link to the same point said earlier by another speaker.** Corroboration is how many
restate it, never a stored count. The same speaker saying it again is no new observation: the earlier one
gains the record in `derived_from` and its `last_seen` moves; `date` stays the first occasion.

### candidate
**An entity a create may repeat**, returned with the create of a kind that declares `novelty` (ADR 0055):
it shares the speaker, an `about` target or the parent, ranked by title. Advice only; the server never merges.

### near duplicate
**A candidate with the same speaker and a near-identical title** (word overlap 0.6 or more) and no link
between the two: a `near_duplicate` warning at write, listed by the doctor. _Avoid_: duplicate (that is one
title twice under a parent, which is refused).

### assessment
**A proposition that could be wrong.** A hypothesis is an open assessment that names what would prove it
wrong; a finding is a supported assessment, usually with `expires`; a need ("clients lack X") is an assessment.
Backed by `evidence`, weakened by `counter_evidence`; how sure we are is read from its status and the
strength of its evidence, never written as a field. A **claim** (a statement specific enough to be wrong, re-checked
on a schedule) is an assessment under a research; a search that found nothing is a tool-run `source` in
`counter_evidence`, never `evidence` (ADR 0081). _Avoid_: statement, hypothesis (as a kind), claim (as a kind).

### option
**Something we could build or do**, resting on assessments (`evidence`) or undercut by them
(`counter_evidence`). A decision chooses or refuses it. _Avoid_: mechanism, candidate (as a kind).

### decision
**A choice that was made.** It rests on assessments (`evidence`), chooses or refuses options, and says what
it accepts (`consequences`). A choice not yet made is an option. A `tentative` decision is made but not yet
settled; it is live, and a revisit is a task, not a field.

### question
**An unknown**: one that blocks work (`blocking`), one we must ask someone (`request`), or two assessments
that cannot both be true (`tension`). What it holds up is in `blocks`. Answered by a decision, a
experiment or an observation. Not an
[ask](#ask), which is the system asking the owner.

### experiment
**A test of assessments whose outcomes were written before it ran** — a spike, a trial, one pass
of agents sent to check an assessment. It cannot run without an `## Outcomes` section.

### horizon
**Whether a project or a research ends.** `bounded`: a delivery, a trip, a build, a question that
gets answered. `ongoing`: career, health, home, a topic followed for years — it has no done status. A bounded project inside an ongoing one names it in `part_of`. _Avoid_: area.

### decompose only on reference
**The rule for splitting a document into entities**: a piece of a document becomes its own observation,
assessment, decision or question only when another entity links to it or it has a status of its own.
Everything else stays text in the document.

### Ontology
The **whole type system** — the set of all registered [EntityType](#entitytype)s. Canonical:
**ontology**. Code: `OntologyStore`, the `ontology` router, `bootstrap/ontology/`. Distinct from a
single `EntityType` ("a schema") and from the [meta-schema](#meta-schema).

### meta-schema
The **JSON Schema that validates a Type *definition***. Canonical: **`meta_schema`** / meta-schema.
Not to be conflated with an [EntityType](#entitytype) (one type's schema) — the meta-schema validates
that an EntityType is itself well-formed.

### plugin
**What extends a vault** (ADR 0042 items 11-13): one installable, versioned, trusted unit shipping
kinds, [aspects](#aspect), guidance, jobs, importers and screens. An agent discovers by plugin:
`intro()` lists plugins, `intro(plugin=…)` gives one plugin's guidance and kinds. Plugin metadata may
declare `read_guidance` and `write_guidance`; shared `guidance` is part of writing. Kind requests
use nonempty canonical `kinds` arrays, including a singleton, and default to reading actual query
filters/operators/relationships/routes. `purpose="write"` returns constraints, plugin guidance and
global/scoped rules; `purpose="both"` is their exact union for only the requested kinds. Singular
`kind` has no alias or scalar coercion. Query support comes from the query compiler, not writable fields. `complete: false` requires following `next_call` before a write. A kind is named
`plugin.kind` (`crm.contact`); two plugins with one name are refused, and a plugin whose required
plugins are missing does not install. A plugin is `bootstrap/plugins/<name>/plugin.yml`
(`name`, `description`, `extends`, `requires`, `kinds`); the vault records the installed ones in
`.a2kay/plugin.yml`. Its optional `catalog` mapping records custom installed plugin discovery
metadata (description, guidance, groups and kind names), using the bundled manifest shape.
Unclaimed registered kinds remain reachable in the owner branch; core kinds have their own branch.
Directory pages expose at most eight whole cards and an exact continuation bound to catalog
revision, selected branch, purpose and visibility (ADR 0068). A bare kind name resolves to `plugin.kind` when exactly one plugin kind has it.
_Avoid_: pack, module, add-on, extension.


### bundled job
A job a2kay ships in its own package (`src/a2kay/bundled_jobs/`): `adopt-inbox`, `import-calls`,
`match-evidence`, `project-attachment`, `write-call-minutes`. It runs from the installed package with no
copy in the vault and no trust grant (ADR 0080); a copy an earlier install left in the vault's `.a2kay/jobs/`
is ignored, and `init` and `migrate` copy none. Distinct from a **vault job**: a file the owner puts in
`.a2kay/jobs/`, still allowed (ADR 0080), trusted per vault plus a hash of the job set. A job's own
writes never fire its own trigger (`JobScheduler._handle_change`).

### aspect
**A plugin's fields on another kind's entity**, in the same file (ADR 0042 item 11). Robin stays a
`person`; writing `crm.stage` makes her a CRM contact, and a2kay keeps `aspects: [crm.contact]` on her.
Fields only, never a body; anything with its own text, history or lifecycle is its own entity
linking to the thing. Fields carry the plugin's prefix (`crm.stage`). `find(…, aspect=…)` filters by
it, `read(…, aspect=…)` shows its fields. _Avoid_: variant, profile (that is the identity kind),
role (a job-title field), extension, marker, sub-kind.

---

## Addressing (URIs)

A2K addresses vault content with `kay://` URIs — a2kay-internal handles (not OKF
contract), returned by a verb/resource and consumed by another.

### entity uri
`kay://entity/{type}/{id}` — a [node](#node)'s address. Backs the `entity` MCP
resource template and every response `uri` field. The resolved URI embeds the bare
VALUES (`kay://entity/project/85`), never the Python-local `type_`/`id_` spelling.

### attachment uri
`kay://attachment/{type}/{id}/{name}` — the store's internal handle to one raw attachment.
Never on the wire: an agent names an attachment by `(ref, name)` and gets it with
`attachment(ref, name, format)` — its bytes under the 1 MiB **wire ceiling**
(`WIRE_BYTES_LIMIT`, refused over it with `attachment_too_large`), or with `format="link"` its
name, type and size. `download`, `fetch_resource` and the resource_link went with mcp-wire-v2.

---

## The agent wire (mcp-wire-v2)

What an agent sees over MCP: eight prefix-free tools — `intro`, `find`, `read`, `create`,
`update`, `delete`, `attachment`, `feedback` — that speak entities, fields and kinds. **No path
on the wire**: no MCP argument or result carries `path`, `frontmatter`, `file`, `file_path`,
`slug`, `args`, `node_uri`, `score` or a `kay://` URI (a contract test scans for them). The
operator's `a2kay admin locate <type/id>` is the one place a file location is a result.

### name addressing
An addressing argument (`ref`, `parent`, `backlinks_of`, `outgoing_of`) takes a `type/id`, or a
**name**: a string one entity answers to, ignoring case — its id, title, an alias or its legal
name (the graph's `node_key`). Several answer → `ambiguous_ref` with candidates; none →
`not_found`, pointing at `find`. A `type/id` naming nothing is `not_found`, never retried as a
name. Code: `services/addressing.py`.

### wire fields and meta
`read` returns `fields` — the effective fields (defaults filled), a
link as `{ref, title}`, without `title` and without any server-owned key — and `meta`, the
server's envelope (`created`, `updated`, `version`, `attachments`, each with its `projection?`). Distinct from
the store's [`Meta`](#meta), which holds a `uri`. Code: `EntityRead`, `EntityMeta`
(`wire/models/`), built once by `services/entity/view.py`.
A reply leaves out what its `ref` already says (a2kay-rded): a `read` and a `find` row send no `type` or `id` (a
model read back takes them from the ref; only a compact row of a text query keeps `type`), a row's
`when_source` is `created` only for a kind that declares a time field, its `summary` leaves out a field at its
default, and a warning every written item of a batch earned is said once in the call's `warnings`.

### batch create
`create(items=[…], defaults={…})`: up to 100 creates in one call and one commit (ADR 0061). Each item takes
a single create's arguments but `attach`; `defaults` holds the `type`, `parent` and `fields` they share (an
item's own value wins, its null drops a default; a default field applies only to kinds that have it, and never
to the item it names). An item's `ref_as: "x"` makes it **`$x`** — a whole string, or `[[$x]]` — in the other
items' `parent`, fields and body; the items run in an order where each follows the ones it names. The result is
`results`, one per item in the order sent: its create's result, or an **item refusal** (`code`, `message`,
`hint`). A refused item refuses only the items naming it (`dependency_failed`), as do items naming each other.
Each item is an ordinary create, so a resent batch returns the first entities. Code: `routers/entity_batch.py`.

### find
The one MCP read-path: `text` (the search tiers `name` / `text` / `partial` / `related`), `type`, `parent`
(`"/"` = the roots), `backlinks_of`, `outgoing_of` with `edge`, `where` with operator suffixes
and partial dates, `order`, `counts`, `fields`, a query-bound cursor. It is the graph router's `query`
verb under its MCP name; the spoke and CLI keep `graph_query` / `a2kay graph query`.

### compact modes
The lean forms of the three discovery reads, for an agent that needs only to know what is there
(ADR 0057): `find(rows="compact")` rows are `ref`, `title` and `status` (and the `fields` asked for);
`read(ref, outline=true)` describes the body (`size`: `lines`, `chars`) and
outlines it instead of sending it, with a `~part` version. `intro(kinds=[…])` returns several kinds as
`kinds`, even for a singleton: identical write definitions appear once in `shared_fields`, and each
card's `shared_fields` indexes those definitions. Query definitions appear once in `shared_queries`,
referenced by each card's `shared_filters` and `shared_relationships`. Required conditions and permitted
relative identifiers remain. Read/both preserve relatives' discovery prose; writing needs their ids.
Every mode keeps the single/batch response ceilings and explicitly refuses an oversized contract or
returns `complete: false` with an executable continuation; it never silently omits rules. Continuation calls use typed `{tool, args}` navigation records;
these are public call arguments, never internal router storage. The retired formatting switches are refused. A
cursor is deflated: a question's cursor carries its ranked head.

A question no entity holds whole degrades in order: first the **partial** rows, entities holding
more than half of its terms (a text of three or more), each naming the terms it lacks (`missing`);
then the `related` rows, only close in meaning. Neither counts in `total`. A `where` field some kinds
in scope do not declare leaves their entities out whole; the page names them (`undeclared`:
field → kinds that have entities). A page with `total` 0 echoes how the call was read (`filter`:
the resolved `parent`, each `where` entry with a class as its values and a date as its bound).

### counts
`find(counts=[<field>, …])`: counts of the whole match set, one breakdown per named field (or
`type`), each up to 20 `{value, count}`, a link field's value as its ref. The generic answer to
"how many by X". `find(fields=[…])` is its row-side twin: the chosen fields' values on every row.

### summary
A kind's `summary:` — up to four scalar or single-link fields — rendered on its `find` rows as
one string, `status=active · horizon=bounded · part_of=project/12`, from the index alone.

### lifecycle class
An enum field's `classes:` (`live`, `open`, `done`, …) group its values. `find(where={"status":
"@open"})` matches a class; a kind's `routes` (shown by `intro(kinds=[…])`) use it.

### web UI
The owner's **own browser view of the vault**, served by the a2kay server on a local address and calling only the
existing verbs. Read-only in v1: browse and search, the proposed tasks of calls, a board of tasks, recent changes,
and a problems dashboard (vault health, pipeline state, data quality, server state). Obsidian can read the same folder
but is never bundled, and an id-canonical link does not resolve there. ADR 0078.

A **web link** is an entity's address in the web UI, `<base>/e/<kind>/<id>`; the server redirects it to the entity's page.
The base is one address per server (`A2KAY_WEB_URL`, else where it listens), stated once in the connect-time instructions;
an agent writes `[ref](<base>/e/ref)` for each entity it names. Not a *link* (a link field's value) and not a *wikilink*.
ADR 0089.

### UI
The **web UI as a software piece**: the top-level `frontend/` project (a React app built by Vite, its build committed in `frontend/dist/`, ADR 0098), built,
tested and gated on its own, and shipped inside the wheel for the server to serve. Not the [web UI](#web-ui) as the
owner's view of the vault, which is what it does; and not [UI model](#ui-model), the ontology projection it reads.
Knows the backend only through the [contract](#contract). ADR 0093.

### contract
**What the [UI](#ui) and the backend promise each other**: the committed `contract/` folder, a JSON schema generated from the
backend's wire models, one sample response per call the UI makes, and `kinds.json` (the shipped kind names, for ADR 0082).
The backend tests that real responses validate against it; the UI tests that its code handles the samples. Neither side
reads the other's source. Not a *write rule* and not an API version. ADR 0093.

---

## Contexts

A2K's concepts appear across several **contexts** (layers). A concept's *meaning* is constant; its
*spelling* is determined by the context. This matters most for the entity's identity fields, whose
canonical names (`type`, `id`) — and one verb param (`format`) — collide with Python builtins.

The contexts, from source-of-truth outward:

| Context | What it is | Identity spelling |
|---|---|---|
| **Storage** | the entity's frontmatter (source of truth) | `type`, `id` |
| **Wire** | MCP tool params + JSON response fields an agent sends/reads | `type`, `id` |
| **Index column** | a column in a derived `*Store` (DuckDB) | `type`, `id` |
| **Model field** | an attribute on an in-memory model/dataclass (`Node`, `EntityURI`, response models) | `type`, `id` |
| **Python parameter / local** | a function argument or local variable in source | `type_`, `id_`, `format_` |
| **Qualified** | the concept expressed *relative to another node* | `parent_type`, `child_type`, `edge_type`, `parent_id` |

**The rule.** An identity concept is its **bare canonical name** everywhere a name is *read* or
*stored* — storage, wire, index column, and model field (a field is accessed as `node.type`; it never
shadows the builtin). It takes the **trailing-underscore quirk** only in the one context where the
name would actually shadow the builtin *in scope*: a **function parameter or local**. Where a
parameter is *also* a wire name (an a2kit verb param), the two are reconciled with a Pydantic alias —
`type_: Annotated[str, Field(alias="type")]` → Python `type_`, wire `type`. In a **qualified**
position the concept carries a semantic prefix and no longer collides, so it stays bare.

This is **enforced, not just documented**: ruff's `flake8-builtins` (`A`) is enabled, so `A002`/`A001`
fire on a bare `type`/`id`/`format` parameter or local — the quirk cannot be forgotten — while `A003`
stays clean because bare *fields* are correct. The quirk lives exactly where the harm is, nowhere else.

---

## Naming conventions (identity vs display vs surface)

| Concept | Canonical | Means | Not |
|---|---|---|---|
| identifier of a type/field/relation/job | **name** | machine identity | title, label |
| human display string of an entity | **title** | what a human reads | name, label |
| an exposed MCP/CLI/HTTP operation | **verb** | a callable surface op | operation, tool, action |
| the classifier of an entity | **type** (`type_` as a Python param/local) | OKF kind-of-thing | kind, schema, entity_type |
| an entity's identity value | **id** (`id_` as a Python param/local) | numeric/slug identity | entity_id |
| the classifier of an edge | **edge_type** | link mechanism | edge_kind |

**One-line laws:**
- A builtin-named identity concept (`type`, `id`, `format`) is **bare** in every data context
  (frontmatter, wire, DB column, model field) and takes the **trailing-underscore quirk** (`type_`,
  `id_`, `format_`) only as a Python parameter or local — see [Contexts](#contexts). Never a
  concept-renaming escape hatch (`entity_type`, `entity_id`). Enforced by ruff `flake8-builtins`.
- Every classifier is a **`type`** (the entity classifier `type`; `edge_type` on its own axis) — never
  a `kind`, except the upstream a2effect `kind` (effect category), which A2K does not own.
- An **Entity** (public) is a **Node** (graph) is a **Document** (on-disk file) — three layer-names for
  one object; use the layer's name.
- A **Relation** (declared) becomes an **Edge** (materialized); a **ref**/**wikilink** is an edge's
  origin; a **backlink** is an edge viewed from its target.
- A **Check** (rule) yields a **Finding** (result); a **Violation** is a new gate-blocking Finding; a
  raised **typed error** is control flow, not a Finding.
