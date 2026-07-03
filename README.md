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
a2kay --help          # CLI surface
```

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
