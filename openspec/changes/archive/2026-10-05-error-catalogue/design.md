## Context

See proposal.md for motivation. State at commit 7add8c4:

- `a2effect` 0.1.0 (shelf, pinned by tag) owns `AppError`: a required class-level `kind`,
  and `to_envelope()` rendering `{type, kind, base_kind, retryable, hint, details, cause,
  envelope_version: "1"}`. There is no `message` key; the prose rides MCP `content` only.
  a2kit and a2web also depend on it.
- `core/typed_errors.py` has 20 classes. `ValidationError` carries most failures, told apart
  by `details["reason"]`. `_validate_or_raise` copies the first finding's reason (for
  example `missing:title`) into `details.reason`, so the "code" of a validation block is
  free text.
- `mcp/server._error_wrap` catches `AppError` only. `FrontmatterError` (a `ValueError`) and
  every other untyped exception fall through to FastMCP's masked tool error.
- `core/version.write_with_precondition` writes `<stem>.conflict.<iso>.<who>.md` when the
  precondition fails and names it in `details.conflict_path`. Its "retry" loop only runs
  while the token still matches (the post-rename re-verify), so it never re-merges onto a
  different base. `check_precondition` (delete, move) already writes nothing.
- `services/jobs/spoke_client` turns an error result into `JobSpokeError(prose)`; the
  envelope is dropped. `bootstrap/jobs/profile_regen.py` catches `NotFoundError` around
  `ctx.read`, which over the spoke never matches — a latent crash on a vault with no
  `profile/me`.
- No bundled job passes `if_version`, so no job depends on conflict files today.

Re-aligned at bc1e6b4 (2026-10-04). Since 7add8c4, main has moved in three ways this change
must follow rather than re-specify:

- `update-merges-items`: `entity.update` requires `version` (renamed from `if_version`); a
  stale one raises `VersionConflictError` with `details.current` in the read shape, and no
  conflict file is written for an update. `delete`/`move` take an optional `version` and
  answer `{expected, actual}` without `current`.
- `typed-index-and-order`: `graph.query` refuses a bad filter as one `ValidationError`
  with `reason="invalid_filter"` and `details.findings` (checks `undeclared_field`,
  `invalid_value`, `bad_operator`, `type_coerce`, `not_filterable`), a bad order as
  `bad_order`, another query's cursor as `cursor_mismatch` and a foreign one as `bad_cursor`.
- `read-size-and-defaults`: `entity.read` refuses an unknown section as `unknown_section`.

Main also raises `duplicate_value` (a `unique` field), `parent_required` (a kind placed under a
parent, created without one), `merge_conflict` (`VaultLockedError`) and `index_drift`
(`DerivedStoreDamagedError`), none of which the first catalogue mapped.

## Goals / Non-Goals

**Goals:**

- One catalogue, one class per code, `code` enforced at class definition.
- Envelope v2 owned by the shelf, not by a2kay.
- No untyped error and no conflict file reachable from any verb.

**Non-Goals:**

- The `reason` fields in result rows (broken-ref rows in `graph.validate_vault` and
  `retrieval.broken_refs`, job return dicts such as `already_adopted`, `no_kernel`,
  `not_pending`). They are result data, not errors, and stay.
- Tool names and response shapes (`mcp-wire-v2`). Link resolution itself (`links-as-values`
  raises `ambiguous_ref`; this change only defines it).
- Validation finding check names (`required_field`, `type_coerce`, …); they stay as they
  are inside `details.findings`.

## Decisions

### D1 — Envelope v2 is `{code, message, hint, retryable, details, envelope_version}`

`type` (a Python class name), `kind` and `base_kind` (effect category) and `cause` (chained
exception text) leave the wire. The agent needs what went wrong (`code`), a sentence
(`message`), what to do (`hint`), whether a retry can work (`retryable`), and the facts to
act on (`details`). `kind` stays a class attribute: it still picks the HTTP status and CLI
exit code, so exit codes do not move. `cause` is logged server-side with the trace id.

`envelope_version` bumps to `"2"`: keys are removed, so a v1 reader would silently read
nulls. The bump is how a reader tells.

`message` is `str(exc)`; the MCP text `content` carries the same string, so the two channels
cannot disagree.

### D2 — `code` is a required class attribute, promoted to `a2effect`

`a2effect` 0.2.0:

- `AppError.code: ClassVar[str]`, snake_case (`^[a-z][a-z0-9_]*$`). `__init_subclass__`
  rejects a concrete subclass without one, exactly as it does for `kind`. An intermediate
  base opts out with a class keyword: `class A2KayError(AppError, abstract=True)`.
  `InputError`, `PolicyError`, `AuthError`, `InfrastructureError` are abstract.
- `UnexpectedDefect.code = "internal_error"`.
- `ErrorEnvelope` becomes the v2 model; `to_envelope()` renders it.
- `a2effect.codes(root) -> dict[str, type[AppError]]` walks the subclasses of `root` and
  raises on a duplicate code. a2kay's catalogue test and the spoke's rehydration both use it.

Co-development per AGENTS.md §3: a2kay points `[tool.uv.sources] a2effect` at the local
shelf clone (`path=`, uncommitted — the shelf guard blocks committing it) while both sides
are built; the shelf change lands with its own tests and tag `a2effect-v0.2.0`; a2kay then
pins the tag. a2kit and a2web stay on 0.1.0 until they choose to move; moving costs them one
`code` per error class.

### D3 — One class per code

`ValidationError` as a catch-all is removed. Each code is one class under `A2KayError`,
named after the code (`IdExistsError`, `VersionConflictError`, …). A raise site picks the
class; it never picks a string. Classes that already are one code (`UnknownTypeError`,
`NoAttachmentError`, `OwnerConflictError`) keep their name and gain `code`.

### D4 — The catalogue

Consumer codes (an agent can receive them from an entity verb). `ref` is `type/id`.

| code | when | details | retryable | kind |
|---|---|---|---|---|
| `not_found` | registered type, no such entity; a parent or link target that must exist does not | `ref` | no | input |
| `unknown_type` | type not registered | `type`, `registered[]` | no | input |
| `ambiguous_ref` | a name resolves to several entities (link, parent, an addressing argument, migration source) | `field?` (the link field, when a link), `argument?` (the parameter, when an addressing argument), `text`, `candidates[{ref, title}]` | no | input |
| `link_target_kind` | every blocking finding is `link_target` | `field`, `ref`, `actual_kind`, `accepted_kinds[]` | no | input |
| `version_conflict` | the `version` a write carries does not match | `expected`, `actual`, `current` (the entity as `read` returns it, with `version`) | yes | policy |
| `id_exists` | create with an id already taken | `ref` | no | input |
| `child_type_not_permitted` | child kind not in the parent's composition | `parent_type`, `child_type`, `permitted[]` | no | policy |
| `cardinality_exceeded` | per-instance or per-parent limit reached | `type`, `scope` (`per_instance`/`per_parent`), `limit`, `parent_type?` | no | policy |
| `referenced_required` | delete of an entity a required relation points at | `ref`, `referrers[]` | no | policy |
| `validation_failed` | validation returned `block` | `findings[{check, field, reason}]` | no | input |
| `entity_unreadable` | the entity's file does not parse (fence, not a mapping, bad YAML, conflict markers) | `ref`, `cause` (one line) | no | infra |
| `double_escaped_body` | body looks JSON-encoded twice | — | no | input |
| `id_required` | a slug-named create with nothing to name the entity by (no id, slug or title) | `type` | no | input |
| `server_owned_key` | a write names a server-owned key (`type`, `id`, `created`, `updated`, `attachments`, `projection_status`, `projection`) as a field to set or unset | `keys[]` (every refused key, one call) | no | input |
| `attachment_name_collision` | an attachment name differs from an existing one only by case or Unicode normalization | `ref`, `name`, `existing` | no | input |
| `attachment_binary_as_text` | a text-named attachment (committed as git content) holds binary bytes | `ref`, `name` | no | input |
| `lfs_missing` | a binary attachment would be written where git LFS is not installed, so it could not be committed | `ref`, `name` | no | policy |
| `attachment_too_large` | bytes over a limit, on ingest or on the wire | `size`, `limit`, `boundary` (`ingest`/`wire`), `uri?` | no | policy |
| `no_attachment` | entity has no attachment to return | `ref` | no | input |
| `ambiguous_attachment` | several attachments, no name given | `ref`, `names[]` | no | input |
| `invalid_filter` | a query filter the ontology rules out | `type?`, `findings[{check, field, reason, value?, allowed?}]` | no | input |
| `bad_order` | a query `order` names no sortable field | `order`, `allowed[]` | no | input |
| `cursor_mismatch` | a cursor replayed against another query | — | no | input |
| `unknown_section` | a read names a section id the body does not have | `section`, `allowed[]` (up to 20 ids) | no | input |
| `duplicate_value` | a `unique` field's value is held by another entity of the kind | `field`, `existing` (ref) | no | input |
| `vault_locked` | a merge of the remote conflicted; writes wait for a person | `files[]` | no | policy |
| `invalid_argument` | a parameter's value is outside its valid set or malformed | `argument`, `allowed[]?`, `value?` | no | input |
| `internal_error` | an untyped exception, or a typed invariant break | `trace_id` | no | bug |

`invalid_argument` and `internal_error` are not in the owner's initial list (D-C2). They are
needed: the self-correcting-errors spec requires wrong-format errors to carry their valid set,
and the MCP boundary needs a code for untyped failures.

`invalid_filter`, `bad_order`, `cursor_mismatch`, `unknown_section`, `duplicate_value` and
`vault_locked` are what main returns today as `details.reason` (re-aligned at bc1e6b4); each
keeps its name as its code, so an agent that learned the reason reads the same word.
`invalid_filter` stays one code with findings rather than one code per problem: a bad filter
usually has several, and the agent fixes them in one go. `bad_operator`, like
`undeclared_field` and `not_filterable`, is a finding's `check` inside `invalid_filter`, not
a code. `cursor_mismatch` is not retryable: the same call fails again; the hint says to start
from the first page. No `busy` code: nothing on main waits for or refuses on a held lock, and
`mcp-wire-v2`'s create dedupe answers a retried create.

Five codes come from changes that archive before this one and raise them as today's
`details.reason`: `server_owned_key` and `id_required` (`entity-is-fields-and-meta`),
`attachment_name_collision`, `attachment_binary_as_text` and `lfs_missing`
(`attachments-behind-a-blob-store`). `id_required` is the owner's
`title_required` (D-C2) under the name `entity-is-fields-and-meta` gave it: after that change
the thing a slug-named create lacks is its id, and a title is only one way to mint it. One
condition, one code. `attachment_unverified` is a projection-status reason (result data), not an error.

Operator codes (CLI, ontology, job and serve verbs; not reachable from an agent's entity
verbs):

| code | when | details | retryable | kind |
|---|---|---|---|---|
| `ontology_invalid` | a type definition fails its checks | `type?`, `check`, `violations[]?` | no | input |
| `job_invalid` | a job's metadata or args are wrong, or its kinds are missing | `job`, `check`, `missing[]?` | no | input |
| `job_failed` | a job failed, timed out or crashed | `job`, `run_id?` | no | infra |
| `trust_required` | job run from an untrusted vault | `vault` | no | policy |
| `no_provider` | a job needs an LLM and none is configured | — | no | input |
| `llm_failed` | the LLM provider failed | `provider` | yes | infra |
| `conversion_failed` | a document conversion failed | `name` | no | infra |
| `search_asset_missing` | bundled embedding model or fts extension absent | `asset` | no | infra |
| `git_failed` | a git command failed | `command` | yes | infra |
| `owner_conflict` | another process owns the vault | `vault` | no | infra |
| `index_drift` | a derived store's indexes lost rows; it is rebuilt on the next start | `store` | no | infra |
| `not_a_vault` | a command was pointed at a folder with no `.a2kay/pack.yml` | `vault` | no | input |

`SyncConflictError` and `SyncValidationError` are deleted by `server-owned-history` (D-H13),
which archives first; they get no code.

Settled while implementing (2026-10-05):

- `template_missing` is dropped: `kinds-without-templates` removed templates, so nothing can
  raise it. `not_a_vault` is added for `NotAVaultError`, the one typed operator error the
  first table missed.
- `ReadVerbWroteError` (a read verb tried to write) and `profile_kernel_unplaceable` are
  `internal_error` (class `InternalError`, kind `bug`): both are invariant breaks. The MCP
  boundary gives a typed `bug` the same trace id treatment as an untyped exception.
- `URIError` folds into `invalid_argument` (`argument` = `type`, `id`, `ref` or `uri`).
  `InvalidArgumentError` is also a `ValueError`, as `URIError` was, so a reader that skips
  unaddressable text keeps catching it.
- `server_owned_key` carries `keys[]`, not `key`: a write can name several, and both raise
  sites already listed them all.
- `child_type_not_permitted`'s parents that would accept the child move from
  `details.valid_parents` to the envelope's `hint`; `details` is the catalogue's three
  fields.
- A call whose arguments do not fit the tool's schema (a missing `version` on
  `entity_update`, an unknown parameter) is checked by FastMCP before the verb runs; a
  middleware turns it into `invalid_argument` naming the argument, so the spec's "update
  without a version fails `invalid_argument` naming `version`" holds on the wire. The tool
  schema still marks `version` required; an in-process Python caller gets a `TypeError`.

Mapping from today's `details.reason` strings (and reason-less raise sites):

| today | code | note |
|---|---|---|
| `unknown_type` | `unknown_type` | |
| `not_found` (and bare `NotFoundError`) | `not_found` | |
| "parent not found or ambiguous" | `not_found` or `ambiguous_ref` | split by candidate count |
| "parent has no indexed path" | `not_found` | |
| `id_exists` | `id_exists` | |
| `child_type_not_permitted` | `child_type_not_permitted` | |
| `cardinality_per_parent_exceeded` | `cardinality_exceeded` | `scope=per_parent` |
| `CardinalityError`, spec reason `cardinality_exceeded` | `cardinality_exceeded` | `scope=per_instance` |
| `referenced_required` | `referenced_required` | |
| `double_escaped_body` | `double_escaped_body` | |
| "create requires id or slug", `id_required` | `id_required` | `type` |
| `server_owned_key` (entity-is-fields-and-meta) | `server_owned_key` | `key` |
| `attachment_name_collision` (attachments-behind-a-blob-store) | `attachment_name_collision` | |
| `attachment_binary_as_text` (attachments-behind-a-blob-store) | `attachment_binary_as_text` | `name` |
| `lfs_missing`, `LfsMissingError` (attachments-behind-a-blob-store) | `lfs_missing` | `name` |
| `ambiguous_ref` (links-as-values) | `ambiguous_ref` | `field`, `text`, `candidates` |
| first finding's reason (`missing:title`, …) from `_validate_or_raise` | `validation_failed` / `link_target_kind` | all findings, not the first |
| `FrontmatterError` / ruamel `YAMLError` on a verb's read | `entity_unreadable` | |
| `conflict_path` + expected/actual/who | `version_conflict` | `current` replaces `conflict_path` and `who` |
| `no_attachment` | `no_attachment` | |
| `ambiguous_attachment` | `ambiguous_attachment` | |
| `attachment_too_large` | `attachment_too_large` | `boundary=ingest` |
| `attachment_too_large_for_wire` | `attachment_too_large` | `boundary=wire` |
| `invalid_format` | `invalid_argument` | `argument=format`, `allowed` |
| `invalid_filter` (`services/query_filter.py`) | `invalid_filter` | `findings` as main; replaces the old spec reason `unknown_filter_field` |
| `bad_order` | `bad_order` | `order`, `allowed` |
| `cursor_mismatch` | `cursor_mismatch` | |
| `bad_cursor` | `invalid_argument` | `argument=cursor` |
| `unknown_section` | `unknown_section` | `allowed` replaces `hint` in details; the hint text stays the envelope's `hint` |
| `duplicate_value` | `duplicate_value` | `field`, `existing` |
| `parent_required` | `invalid_argument` | `argument=parent` |
| `merge_conflict` (`VaultLockedError`) | `vault_locked` | `files` |
| `index_drift` (`DerivedStoreDamagedError`) | `index_drift` | `store` |
| `bad_since` | `invalid_argument` | `argument=since` |
| `invalid_resource_uri` | `invalid_argument` | `argument=uri` |
| `invalid_attachment_name` | `invalid_argument` | `argument=name` |
| `attachment_out_of_bounds` | `invalid_argument` | `argument=name`; the name escapes the entity folder |
| `attachment_not_a_file` | `invalid_argument` | `argument=file_path` |
| `attachment_type_not_allowed` | `invalid_argument` | `argument=media_type`, `allowed` |
| `args_unexpected_keys` | `invalid_argument` | `argument=args`, `allowed` |
| `placement_arg_invalid` | `invalid_argument` | `argument=args` |
| "attach requires file_path or data" / "a name" / "requires a parent" | `invalid_argument` | |
| `ambiguous_source` (migration writer) | `ambiguous_ref` | `text=source` |
| `profile_kernel_unplaceable` | `internal_error` | unreachable with a loaded ontology; a bug |
| `malformed_schema` | `ontology_invalid` | `check=malformed_schema` |
| `pattern_cardinality_mismatch` | `ontology_invalid` | `check=pattern_cardinality_mismatch` |
| `unknown_inline_kind` | `ontology_invalid` | `check=unknown_inline_kind` |
| `core_kind` | `ontology_invalid` | `check=core_kind` |
| `FilePatternCollisionError`, spec reasons `file_pattern_collision`, `ordinal_without_parent`, `template_required` | `ontology_invalid` | same `check` names |
| `TemplateMissingError` | — | gone with templates (`kinds-without-templates`); no code |
| `job_kinds_missing` | `job_invalid` | `check=job_kinds_missing` |
| "job not found", "job invalid" (`JobError`) | `job_invalid` | `check=job_not_found` / `job_metadata_invalid` |
| `URIError` (bad type, id, anchor or uri) | `invalid_argument` | `argument=type`/`id`/`ref`/`uri` |
| `ReadVerbWroteError` | `internal_error` | |
| `job_args_invalid` | `job_invalid` | `check=job_args_invalid` |
| `owner_conflict` | `owner_conflict` | |

`check` values inside `ontology_invalid` and `job_invalid` are details, not codes: an
operator reads them; no agent branches on them.

### D5 — A version conflict hands back the current entity; no conflict file

Main already does this for `update` (`update-merges-items`); what is left is the code, the
same `current` on `delete` and `move`, and deleting the dead conflict-file helper.

`write_with_precondition` and `check_precondition` raise `VersionConflictError` with
`current` = the entity built from the file as it is now, in the read model, including its
`version`. `conflict_path()` and the sibling write are deleted; `who` and `when_iso` leave
the signature. The post-rename re-verify stays: if another writer's save lands between the
check and the rename, the result is `version_conflict` with that writer's content as
`current`. The memory store raises the same shape. `force` is unchanged.

Jobs: a job that passes `if_version` receives `VersionConflictError` (rehydrated, D7) and
either re-applies its change to `details.current` and retries with its version, or lets the
error end the run, which the job runner records as a failed run. No bundled job passes
`if_version` today, so none changes. Conflict files already in a vault stay where they are;
the owner reviews and deletes them by hand (the generated `.gitignore` already ignores
`*.conflict.*.md`, D-H5).

### D6 — Parse failures are `entity_unreadable` at the file store

`services/files` (the only code that parses entity files, per `entity-is-fields-and-meta`)
catches `FrontmatterError` where it reads an entity for a verb and raises
`EntityUnreadableError(ref, cause)`. Walks that survive one bad file (the gate, vault
validation, feedback, provenance) keep catching `FrontmatterError` and keep reporting the
`frontmatter_parse` finding; they are reports, not verb failures. `FrontmatterError` stays a
`ValueError` inside `core/frontmatter_io` — it never crosses the store boundary.

### D7 — Both boundaries carry the envelope

- MCP: `_error_wrap` catches `AppError` → envelope; catches any other `Exception` → logs it
  with a fresh trace id (the D-H7 trace id when `server-owned-history` has landed), wraps it
  as `UnexpectedDefect` (`internal_error`, `details.trace_id`) → envelope. `content` is the
  envelope's `message`.
- Spoke: `SpokeClient._call` reads `structured_content["error"]`, looks the code up in
  `a2effect.codes(A2KayError)` and raises that class with the same message, hint, retryable
  and details. An unknown code (a newer server) raises `JobSpokeError` carrying the
  envelope. This fixes `profile_regen`'s `except NotFoundError` over the spoke.

## Rejected

- **A local wrapper over a2effect** (an a2kay `to_envelope_v2()` that reshapes v1). Two
  envelope shapes in one process, one of them owned by nobody on the shelf, and the `code`
  rule could not be enforced at class definition without reaching into the base. AGENTS.md
  §3: promote, don't fork.
- **Keeping `reason` strings** (only adding a top-level `code` copied from them). The string
  stays free text set at each raise site, nothing checks it against a list, and the
  catch-all `ValidationError` keeps one class meaning thirty things.
- **Keeping the conflict file alongside `current`.** Nobody reads it; the history commit
  (`server-owned-history`) already keeps every prior version.
- **`envelope_version` staying `"1"`.** Removing keys under the same version makes an old
  reader's `env["type"]` a silent `KeyError` far from the cause.

## Risks / Trade-offs

- [Vault prompts, skills or the constitution match on `details.reason` or `type`] → before
  switching, grep the vault's prompt and skill text for `reason`, `NotFoundError`,
  `ValidationError`, `conflict_path` and update them in the same step as `mcp-wire-v2`
  (D-W7 does the same for tool names).
- [`current` makes a conflict response as large as a read] → it replaces a second `read`
  round trip the agent would make anyway.
- [Other specs still say "fails with reason X"] → `ontology-engine`, `bootstrap-ontology`,
  `distilled-overlay` and `fastmcp-native-composition` ("Error envelopes keep their shape")
  are outside this change's delta list; their `reason X` reads as `code` per the mapping
  table above until each is next touched. The frozen-envelope snapshot tests they cite are
  replaced by v2 snapshots in this change.
- [a2effect 0.2.0 breaks a2kit/a2web on bump] → they pin by tag; the bump is theirs to take.

## Migration Plan

1. Land a2effect 0.2.0 on the shelf (tests there), tag it.
2. a2kay pins the tag; switch classes, raise sites, boundaries, conflict path in one change.
3. No data migration. Existing `*.conflict.*.md` files are left for the owner.

Rollback: revert the a2kay change and pin `a2effect-v0.1.0` again.
