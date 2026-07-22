## Context

Getting a binary *into* the vault is broken and silently corrupting (proposal §Why). The
public ingress is `entity_create/update(file: bytes)`; an LLM caller cannot produce raw
bytes, and handing that param a **path string** UTF-8-encodes it and writes the literal
path as the file's content. Every binary in the K→vault migration was hand-copied into
the entity's attachments directory.

[[0034-attachment-ingestion-mode-matched-widget-first]] settled the strategy — no single
ingress; match the mechanism to the deployment mode — but is **Status: Proposed**, gated
on four validation items. This change therefore implements only the parts that do not
depend on unvalidated client behavior.

Current state, as it actually exists in the tree (this corrects three details the
proposal and ADR state loosely):

- `_attach` lives in `routers/_entity_attachments.py:100` as a **method**, not a type
  alias. There is no `_attach = bytes` alias anywhere.
- Attachment storage is `{dir}/attachments/` for a container entity and
  `{stem}.attachments/` for a leaf — **not** a dotted `.attachments/`
  (`core/attachments.py:attachments_dir`).
- There is **no `k_status` field** in the ontology. Kinds declare a plain
  `status: string`. The quarantine flag is therefore `status: unlinked`.

Two caps coexist and must not be conflated: `_MAX_ATTACHMENT_BYTES = 100 MiB` (store cap,
`_entity_attachments.py:31`) and `WIRE_BYTES_LIMIT = 1 MiB` (outbound wire ceiling,
`core/attachments.py`).

Since ADR 0034 was written, the **owner-bridge shipped**: the primary local deployment is
now one long-lived `a2kay serve --transport http` daemon on loopback `127.0.0.1:8000`
with N Claude Code sessions attached, not stdio. The ADR's "stdio only" gate for
`file_path` predates that and would remove the param from the exact configuration in
daily use. This design gates on **same-host** instead (see D2), which amends ADR 0034
clause ①.

## Goals / Non-Goals

**Goals**

- Remove the inline-bytes footgun from the public verb signature outright.
- Give the local operator a working path-based ingress that survives the owner daemon.
- Make a synced cloud-drive folder a first-class, quarantined drop zone the agent
  proactively triages — the one transport identical across local, remote, and mobile.
- Fix the two prerequisite bugs (`_attach` append-without-dedup; size cap applied after
  bytes are already in memory) before any new ingress rides on them.
- Keep "always store the original" an invariant, so evidence `basis` is never capped at
  `asserted` by a discarded source.

**Non-Goals**

- **Phase 2 — the FastMCP `FileUpload` MCP-App widget.** Deferred: ADR 0034 gates it on
  a Claude Code CLI PoC and an end-to-end widget↔a2kay validation, neither of which has
  run. Building it now is speculative.
- **Phase 3 — guarded server-fetch-URL (`file_url`).** Deferred until a web-source need
  actually bites; SSRF-hardening is real work with no current consumer.
- **Auto-linking an adopted file to a real entity.** That is both the security hole and
  the wrong-link hazard; linking stays conversational.
- A generic OAuth cloud-storage connector. The drop folder is backed by whatever the user
  already syncs into it (Drive, iCloud, Taildrop, Syncthing, `gws` downloads) — that is
  configuration, not code.
- Changing the 1 MiB outbound wire ceiling. Only the on-disk store cap moves (D10).

## Decisions

### D1 — Delete `file: bytes` from the router signature entirely, not per-surface

`create`/`update` lose the `file` param outright rather than keeping it and filtering it
off the MCP schema. Rationale:

- Nothing consumes it internally: no job, no `ctx` verb, no CLI path passes `file=`
  (`ctx` maps `entity_create`/`entity_update` and never supplies bytes; the CLI derives
  argparse from the signature, where a `bytes` param is unusable anyway).
- Keeping it on cli/api while hiding it on mcp buys nothing and leaves two divergent
  signatures for one method.
- ADR 0034 clause ⑤ is satisfied by `_attach(file: bytes, ...)` remaining the internal
  byte sink, fed by whichever ingress ran.

`attachment_name`, `attachment_media_type`, and `attachment_role` survive — they now
describe a file named by `file_path` instead of by inline bytes.

*Alternative rejected:* keep `file` as a "tiny-file fallback". ADR 0034 already rejected
this — it is the bug's respawn point.

### D2 — Gate `file_path` on **same-host**, by schema absence

Register `file_path` when the server is stdio **or** bound to a loopback address
(`127.0.0.1`, `::1`, `localhost`); omit it from the tool schema when bound to a routable
interface. Not a runtime `if remote: raise` — the param must be *invisible*, so the model
never sees a param it can misuse, and so a future remote VPS cannot be talked into
reading its own filesystem.

Implementation seam: `serve.build_serve_server` already carries `transport` and the bind
host in scope at the call site of `fastmcp_server_from_components`. Thread a computed
`same_host: bool` through to the registration loop in `fastmcp_server.py`, which already
demonstrates signature rewriting (`_error_wrap` sets `__signature__`, which is what
FastMCP introspects for the JSON schema). When `same_host` is false, register `create`
and `update` with a `__signature__` that omits `file_path`.

This is the cheapest of the three seams the codebase offers, and the only one that can
vary the *schema* rather than merely a verb's presence. It does not touch `VerbMarker`,
`_SURFACES`, or `verb_derivation` — the surface axis stays `(mcp, api, cli)`.

**This amends ADR 0034 clause ①** ("registered only on stdio transport"). The ADR's stated
intent — "the file is already on the same machine" — is preserved; only the test for it
changes, because loopback HTTP now satisfies that intent and stdio no longer exhausts it.

*Alternative rejected:* register `file_path` unconditionally with guards. It re-opens the
class of footgun the ADR closed, and on a remote VPS silently reads the *server's* disk.

### D3 — `stat()`-cap and `is_file()` **before** reading

The `file_path` branch resolves the path, then asserts in order, before any read:
`is_file()` (rejects directories, FIFOs, device nodes — no hang on a FIFO) and
`stat().st_size <= _MAX_ATTACHMENT_BYTES` (no 20 GB slurp). Only then `read_bytes()` and
hand off to `_attach`, whose existing post-read length check remains as a belt-and-braces
guard. `attachment_name` defaults to the path's basename; media type is resolved from the
path by the existing `_resolve_media_type`.

### D4 — `_attach` upserts by name

`_attach` currently **appends** to the `attachments` frontmatter list with no dedup, so a
re-run poisons the entity: `_select_attachment` then sees `len(candidates) > 1` and every
name-less `download` fails `ambiguous_attachment`. Change to upsert — replace the entry
whose `name` matches, else append. The stored bytes are overwritten at the same path,
which is already the behavior. Idempotent re-ingest is a precondition for the adopt-sweep
(D6), which will re-see the same file on every tick.

### D5 — The adopt-sweep is a job on an interval, not the fs watcher

The existing `services/watcher.py` is the wrong vehicle: its filter accepts only `.md`
(every attachment binary is invisible to it), it hardcodes `layout.vault_root`, and its
per-burst action is fixed to `admin_router.reconcile()`.

Instead: a bootstrap job `adopt_inbox` in `src/a2kay/bootstrap/jobs/`, added to
`BOOTSTRAP_JOB_NAMES`, declared with an **interval schedule and no triggers**:

```python
__a2kay_job__ = {"name": "adopt-inbox", "schedule": "2m", "triggers": [], "timeout_seconds": 300}
```

Backstop-only, deliberately: the `ChangeEventBus` only carries vault entity events, so a
directory outside the vault has no event source to be reactive to. A synthetic
watcher-driven event is possible later but is not worth the watcher surgery now.

Note the job runtime is **spoke-gated** (`make_job_trigger_service` returns immediately
when `ctx.internal_url is None`) and inert until the vault is trusted. Both are correct
for this job: adopting foreign files is exactly the operation that should require trust.

### D6 — Per-file sweep algorithm

For each entry directly under the configured drop directory:

1. **Skip** dotfiles, `~$*`, and the suffixes `.part`, `.tmp`, `.crdownload`, `.download`,
   `.icloud` (iCloud placeholders are stubs, not the file).
2. **Settle**: skip unless `mtime` is at least `_SETTLE_SECONDS` (default 30) in the past.
   A file still syncing is not yet a file.
3. **Guard**: `is_file()`, then `stat()`-cap, then the `_attach` media-type allowlist —
   the same guards D3 imposes, re-imposed here because the drop folder is an untrusted
   ingress.
4. **Dedup** by `sha256` of the content. Sync conflict-copies (`report (1).pdf`) are
   certain, and the sweep re-sees every file on every tick, so dedup is what makes the job
   idempotent.
5. **Adopt**: create a quarantined `inbox_file` entity carrying the bytes as its
   attachment, then emit an audit entry.
6. **Never delete the source file.** The drop folder is a *synced* folder — deleting
   propagates the deletion to the user's phone and other devices. Idempotence comes from
   the hash index (4), not from consuming the file.

### D7 — `inbox_file` kind, quarantined by `status: unlinked`

A new kernel-pack kind `src/a2kay/bootstrap/packs/kernel/ontology/inbox_file.yml`,
`shape: leaf` (so its attachment lands in a sibling `{stem}.attachments/`), with fields
`title`, `status` (`unlinked` on adopt), `sha256`, `origin_path`, `adopted_at`. No
`projection` block — an adopted file is not yet known to be a projecting artifact; the
user's triage decides that when they link it.

The kind is deliberately *not* a real evidence kind. It is a quarantine holding pen whose
only lifecycle is: adopted → triaged → linked into a real entity → cleared.

### D8 — Triage surfaces: a typed `intro` section **and** a `validate_vault` finding

Two nags, because one is a prompt and the other is a check:

- **`intro`**: a new `inbox` entry in `meta.py:_ALL_SECTIONS` with a builder in
  `services/discovery.py` and an `InboxSection` field on `IntroResult`, listing unlinked
  inbox files (name, media type, adopted_at). This is the "3 new files arrived since we
  last talked" prompt. Chosen over appending prose to the context overlay because the
  overlay is regenerated by the `intro_regen` job and would clobber it.
- **`validate_vault`**: an `unlinked_inbox` `SchemaFindingRow` per unlinked inbox file.
  The report's `summary` auto-derives from `row.check`, so this needs no summary code and
  no signature change to the verb.

### D9 — Always store the original

No extract-and-discard path exists or is added. `basis` derives from the strongest *linked
evidence entity*, so a discarded original permanently caps extraction at `asserted`. The
only non-store case (a web source whose canonical copy is a URL) belongs to Phase 3 and is
out of scope here.

### D10 — The drop directory is `A2KAY_INBOX_DIR`; the store cap rises to cover it

**Configuration.** The drop directory is read from the `A2KAY_INBOX_DIR` environment
variable. This matches the conventions already in the tree (`A2KAY_VAULT`,
`A2KAY_CONFIG_HOME`) and the job sandbox already reads env directly —
`bootstrap/jobs/project_attachment.py` reads `A2KAY_VAULT` the same way, so the job needs
no new `ctx` surface. **Unset means the sweep no-ops** and returns
`{"adopted": 0, "skipped": "no inbox configured"}`, so the feature is opt-in with zero
config surface and cannot fail on a machine that has not set it. In practice it is set in
the launchd plist for the owner daemon.

*Alternatives rejected:* an instance-profile key (the job would need a profile verb on the
`api` surface, which does not exist); a vault-local `.a2kay/inbox.yml` (encodes a
machine-specific absolute path into portable, git-committed vault content — wrong layer).

**Store cap.** `_MAX_ATTACHMENT_BYTES` rises from 100 MiB to **1 GiB**. The proposal's own
motivating targets — genome VCFs, 155 MB call recordings — exceed the current cap and
would be rejected at adopt time, leaving the original pain unfixed for exactly the files
that most need the drop folder. One cap, one number: the `file_path` ingress and the
adopt-sweep share it rather than diverging. `WIRE_BYTES_LIMIT` (1 MiB) is untouched, so an
oversized attachment still refuses to stream and returns a `resource_link` instead — the
store cap governs only what may land on disk, never what crosses the wire.

## Risks / Trade-offs

- **Removing `file` is a breaking schema change on two MCP-visible verbs** → The tool
  *count* is unchanged, so the frozen-thirteen surface invariant still holds; but every
  existing test that attaches via `file=` must move to `file_path=` with a tmp file. Sweep
  the test suite as part of the change, not after.
- **On a remote (non-loopback) deployment, Phase 1 leaves the drop folder as the *only*
  ingress** → Accepted and intended: that gap is exactly what Phase 2's widget closes, and
  ADR 0034 gates the widget on validation that has not run. The drop folder genuinely
  works remotely.
- **`same_host` is computed from the bind address, and a misconfigured `0.0.0.0` bind on a
  machine the user considers "local" silently drops `file_path`** → The absence is
  discoverable (the param is missing from the tool schema, not failing at call time), and
  `0.0.0.0` is the correct trigger to be conservative about.
- **The sweep re-reads and re-hashes every file in the drop folder every 2 minutes** → At
  inbox scale (tens of files) this is trivial. If the folder grows to thousands, hash by
  `(size, mtime)` first and only content-hash on a match. Not worth doing now.
- **The drop folder can rot into a second forgotten inbox** → That is precisely what D8's
  two nags exist to prevent; `validate_vault` makes it a checkable condition rather than a
  hope.
- **A hostile file in a synced folder is adopted with only allowlist + size guards** →
  Mitigated by quarantine: an `inbox_file` is never auto-linked and never projected, so an
  adopted file is inert until a human classifies it. The allowlist and cap are re-imposed
  at adopt time rather than trusted from the ingress.

## Migration Plan

Ship in dependency order, each step green on `make check`:

1. §7 bug fixes (`_attach` upsert-by-name; stat-before-read helper). Independent of every
   ingress; makes the rest safe to build on.
2. §1 remove `file`; §2 add `file_path` + the `same_host` schema gate. Migrate the test
   suite's `file=` call sites in the same step.
3. §3 the `inbox_file` kind, the `adopt-inbox` job, and the two triage surfaces.

Rollback is per-step and local: the sweep is a job (removable from `BOOTSTRAP_JOB_NAMES`
with no schema impact), and the schema gate is one boolean at the registration site.

Existing vaults: `install_bootstrap` is skip-if-exists, so the new kind and job reach an
already-installed vault only under `force=True` or via the normal pack-install path. Note
this in the change's follow-ups rather than special-casing it here.

## Open Questions

1. **Does the `k` pack need `inbox_file`, or is kernel enough?** `k` extends `kernel`, so
   kernel placement covers both; confirm no k-specific field is wanted.
2. **Reaching an already-installed vault.** `install_bootstrap` is skip-if-exists, so the
   new kind and job land in an existing vault only under `force=True`. Decide whether this
   change ships a migration step or leaves it to the normal pack-install path.

*(Resolved during shaping: the drop-directory config location → D10 `A2KAY_INBOX_DIR`; the
100 MiB cap vs. the 155 MB use case → D10, cap raised to 1 GiB.)*
