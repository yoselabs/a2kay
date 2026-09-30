# a2kay

Personal knowledge base as an MCP application. Multi-instance, ontology-driven, files-canonical, claude.ai-accessible.

Built on [a2kit](../a2kit). One `.md` file = one entity. Folders are convention; binaries are attachments. Graph index is derived. Exit cost = `kill a2kay`; the vault remains a plain folder of Markdown.

## Status

v0.1 foundation in flight. See `openspec/changes/a2kay-foundation/` for the active change.

## Quickstart

```bash
make bootstrap        # uv sync + install deps
make test             # pytest
make lint             # ruff
make typecheck        # ty
a2kay init            # make the current folder a knowledge base (the only command that does)
a2kay serve           # every other command refuses a folder `a2kay init` has not made a vault
```

## Known limitations

- **One session per vault (for now).** Each session opens the vault's DuckDB sidecars
  read-write, and DuckDB takes a process-exclusive lock, so only one live a2kay session
  per vault is supported today. Opening a second session (e.g. a second Claude Code
  window) will **refuse with a clear message** — `a2kay: ... already serving vault <path>
  ... only one session per vault ... until multi-session (local-owner) serving lands` —
  and exit non-zero. This is expected, **not** corruption. Multi-session serving is
  tracked in `openspec/changes/serve-local-owner-bridge/` (lands after the a2kit →
  FastMCP-helpers sunset).

## Layout

```
src/a2kay/
  core/         pure libraries (file_pattern, frontmatter_io, uri, typed_errors)
  services/    stateful services (validation, graph_store, audit_store)
  routers/     a2kit verb routers (ontology, entity, graph, admin)
  bootstrap/   shipped ontology kinds + templates
  conversion/  pluggable conversion engines (markitdown / docling / unstructured)
  cli/         CLI plumbing
```
