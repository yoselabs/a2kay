# a2kay

Personal knowledge base as an MCP application. Multi-instance, ontology-driven, files-canonical, claude.ai-accessible.
Why it exists and what it is made of: [docs/value-proposition.md](docs/value-proposition.md).

Built on [a2kit](../a2kit). One `.md` file = one entity. Folders are convention; binaries are attachments. Graph index is derived. Exit cost = `kill a2kay`; the vault remains a plain folder of Markdown.

## Status

v0.1 foundation in flight. Open work is tracked in beads (`bd ready`).

## Quickstart

```bash
mise install          # the pinned tools (uv, just, node, ...)
just install          # uv sync --project backend --locked, pnpm install --frozen-lockfile --dir frontend, the commit hooks
just check            # the gate; `just test`, `just lint`, `just typecheck` are its steps
just build            # the one app: frontend/dist (the committed build) copied into the backend package, then the wheel
a2kay init            # make the current folder a knowledge base (the only command that does)
a2kay serve           # every other command refuses a folder `a2kay init` has not made a vault
```

## The MCP surface

An agent sees eight tools: `intro` (call it first: the owner, the kinds with counts, what is
live and new, the one call per everyday question), `find` (words, ids, kind, parent, links and
field values in one call), `read`, `create`, `update`, `delete`, `attachment` and `feedback`.
Every result names an entity as `type/id`; every addressing argument also takes a name one
entity answers to. No file path, frontmatter or `kay://` URI reaches the agent; the tool list
fits 12 KB (`backend/tests/contracts/mcp_tool_list.snapshot.json` pins it). Operators keep the CLI
(`a2kay <router> <verb>`, e.g. `a2kay admin locate project/85`); bundled and vault jobs reach the
same verbs over the internal spoke as `<router>_<verb>`.

## Known limitations

- **One server per vault.** A vault has one owner process, held by an `owner.lock` file the
  kernel releases if the process dies. A second `serve` on the same vault refuses with
  `owner_conflict`; CLI read verbs (`a2kay graph doctor`, `a2kay admin locate`) run beside it,
  CLI writes do not. Many agent sessions share the one server over HTTP or `a2kay bridge`.
- **The port opens after the boot index pass** (seconds on a few thousand entities, longer on a
  cold rebuild). Binding first is a known follow-up.

## Layout

```
backend/src/a2kay/      (the Python package; frontend/ is the web UI, contract/ the file they share)
  core/         pure libraries (file_pattern, frontmatter_io, uri, typed_errors)
  services/    stateful services (validation, graph_store, search, audit log)
  routers/     a2kit verb routers (ontology, entity, graph, admin)
  bootstrap/   shipped ontology kinds and jobs
  conversion/  pluggable conversion engines (markitdown / docling / unstructured)
  cli/         CLI plumbing
```
