# Tasks — entity-attachments

Tests-first (AGENTS.md §2). Whole-codebase `make check` green, no carve-outs (§1). Async verbs via `asyncio.run`, not pytest-asyncio. Throwaway vaults under `tmp_path`; never touch the real vault.

## 1. Path-safety helper (core)
- [x] 1.1 Write tests: name sanitization reduces to a basename and rejects empty / `.` / `..` / separator-bearing names; `assert_within(base, candidate)` passes for an in-tree path and raises for a `..`/absolute escape.
- [x] 1.2 Add a small helper in `core/` (e.g. `attachments.py`): `safe_attachment_name(name) -> str` and `resolve_within(root, ref) -> Path` (raises on escape). Pure, no I/O.

## 2. Attachment storage + frontmatter model
- [x] 2.1 Write tests: attaching bytes stores them under the entity's directory (container → `{dir}/attachments/{name}`; leaf → `{stem}.attachments/{name}`) and appends `{name, media_type, size, role}` to the entity's `attachments` frontmatter; `0..N` accumulate.
- [x] 2.2 Implement the store-and-record path in `routers/entity.py` (or a helper): compute the storage path from the entity, assert-within the entity dir, write bytes, update `attachments`. No conversion.

## 3. Attach via create/update (entity router)
- [x] 3.1 Write tests: `create(kind, parent, file=<bytes>, attachment_name=...)` creates the entity AND attaches; `update(kind, id, file=..., attachment_name=...)` attaches to an existing entity; size cap → `attachment_too_large`; type not allowed → `attachment_type_not_allowed`; bad name → `invalid_attachment_name`. All guards fire BEFORE writing.
- [x] 3.2 Add optional `file: bytes | None` + `attachment_name: str | None` to `create` and `update`; wire the guards (`_MAX_ATTACHMENT_BYTES`, media-type allowlist) + storage. Keep the existing create/update behavior when no file is supplied.

## 4. Node-scoped, boundary-checked download (entity router)
- [x] 4.1 Write tests: `download(kind, id, name=)` returns that attachment's bytes; no `name` + one attachment → returns it; no `name` + several → `ambiguous_attachment`; none → `no_attachment`; an attachment reference resolving outside the vault → `attachment_out_of_bounds` (no read); `format="link"` → `not_implemented`.
- [x] 4.2 Rewrite `download` to accept `name`/`format`, resolve the attachment via the entity's `attachments` (fall back to the legacy single `attachment` field for old stubs), and `resolve_within(vault_root, ref)` before reading. Update `DownloadResult` (name + bytes; reserve link).

## 5. Re-surface download to MCP + invariant
- [x] 5.1 Update `tests/routers/test_mcp_surface.py`: the MCP set is now the eleven including `download`.
- [x] 5.2 Change `download`'s decorator from `surfaces=_CLI` to MCP (`@a2kit.read()`), keeping it node-scoped/safe. Leave `upload` CLI-only.

## 6. Gate
- [x] 6.1 Confirm the old CLI-only `upload`→convert→stub path and its tests still pass (B1 is additive; conversion untouched).
- [x] 6.2 Run `make check` — full green, no carve-outs. Run `openspec validate entity-attachments --strict`.
