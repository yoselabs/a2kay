# Entity attachments

## Why

The real vault shows that binaries are overwhelmingly **raw sidecars of an entity, kept unconverted**: a `call` note carries two `.wav` recordings (65-155 MB) referenced from its frontmatter; a `project` carries decks, roadmaps, and diagram `.png`s in its folder. The knowledge lives in the markdown; the files are evidence. a2kay's current model (ADR 0021/0022: `upload` one file → convert in-process → create a stub entity) is the *minority* case and, worse, parses untrusted binaries **inside the server process** and lets `download` follow `../` out of the vault.

This change makes attachments a first-class, `0..N`, **raw** property of any entity, and makes retrieval node-scoped and boundary-safe. It deliberately does **not** convert — most files never need it (audio, diagrams), and conversion is a separate, sandboxed, per-kind projection (a follow-up change) rather than a hidden step on the write path. B1 is additive: it introduces no new parse path and lands a concrete security fix (the download traversal).

## What Changes

- **Any entity can carry `0..N` raw attachments.** `create` and `update` accept inline `file` bytes plus an `attachment_name`; the bytes are stored under the entity's own directory and recorded in the entity's `attachments` frontmatter list (`{name, media_type, size, role}`). No conversion, no stub entity — the file is a sidecar of the entity it was attached to.
- **Attaching is guarded.** The `attachment_name` is sanitized to a bare basename (no path segments, no traversal); the payload is size-capped and checked against a media-type allowlist; the resolved storage path MUST stay within the entity's directory.
- **`download` is node-scoped and boundary-safe.** `download(kind, id, name?, format="bytes")` returns the bytes of a named attachment of that entity (or the sole attachment when unambiguous). The resolved path MUST be inside the vault — a `..`-bearing or absolute `attachment` reference is refused (`attachment_out_of_bounds`), closing the current traversal exfiltration. `format` reserves `"link"` for a later served-retrieval change; B1 implements `"bytes"`.
- **`download` returns to the MCP surface.** It is node-scoped and safe, so it rejoins the agent tools; the frozen surface invariant moves from ten to eleven. `upload` stays CLI-only and untouched in B1 (its removal and the sandboxed conversion land in the projection follow-up).

## Impact

- Affected specs: new `entity-attachments` capability (the raw-attachment model + guards); `entity-crud` (`download` node-scoped + boundary-checked + named + `format`); `mcp-surface` (invariant → eleven, `download` added).
- Affected code: `routers/entity.py` (`create`/`update` accept `file`+`attachment_name`, store sidecar + record frontmatter; `download` gains `name`/`format` + boundary check; `download` re-surfaced to MCP), `routers/responses.py` (`DownloadResult`/attachment metadata), `core/` (a small path-safety helper — sanitize name, assert-within).
- Non-goals (later changes): binary→markdown **conversion/projection** (moves to a sandboxed per-kind job, ADR 0021/0022 reworked then), the `upload` verb's removal, `format="link"` served retrieval, and the drop-path/FTP job that mints entities from streamed files. Depends on nothing; the projection follow-up depends on this + `jobs-on-demand-args`.
