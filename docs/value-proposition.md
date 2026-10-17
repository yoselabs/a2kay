# Why a2kay

a2kay is a **graph database built for AI agents**, whose storage is a folder of Markdown and YAML
a person can read, edit and keep in git. Around that store it carries the wiring a knowledge base
needs to stay alive: typed kinds, links, search, rich files turned into text, and background jobs.

## The one-paragraph pitch

An agent working for you needs memory it can query like a database and you can read like a
notebook. A folder of notes is readable but not queryable; a database is queryable but opaque, and
handing an agent raw SQL hands it the schema design too. a2kay sits between: the agent sees typed
entities, fields and links through a small tool surface tuned for a model's context, while every
entity stays a plain `.md` file with YAML frontmatter that outlives the software.

## What it is made of

| Layer | What it gives |
| --- | --- |
| **Vault** — Markdown + YAML files | The only truth. Human-readable, diffable, editable by hand; history in git (attachments in LFS). Exit cost: stop the server, keep the folder. |
| **Ontology** — kinds as YAML | Typed entity kinds (project, research, assessment, decision, call, person…), their fields, enums with lifecycle classes, links and child kinds. The ontology is a projection of kind definitions, the same way a note file is a projection of an entity. |
| **Graph** — derived index | Nodes, typed edges, typed field values, domain time. Rebuildable from the vault at any time; answers "what links here", "what is live", "newest first", counts and facets in milliseconds. |
| **Search** — derived index | Exact ids, dates and phrases; keyword ranking; semantic similarity; one hit per entity, each saying how it matched. |
| **Agent surface** — eight MCP tools | `intro find read create update delete attachment feedback`. Entities addressed as `type/id` or by name; no paths, no file formats, no storage words; errors carry a code, a hint and the valid values. Under 8 KB of tool definitions per session. |
| **Rich files** | PDFs, audio, images and documents attach to entities and are projected into searchable text in the background. |
| **Jobs** | Trusted background jobs per vault (inbox adoption, source extraction, attachment projection, evidence matching), triggered on schedule or on change, calling the same verbs over an internal spoke. |
| **One surface for everyone** | Agents, the CLI, jobs and the web UI call the same verbs and get the same shapes. |

## Why not the alternatives

| Alternative | What it lacks |
| --- | --- |
| A folder of notes + grep | No types, no links as data, no "what is live / newest", no semantic search; an agent reverse-engineers the store on every question. |
| Give the agent Postgres | The agent designs and polices the schema itself; data is unreadable without the software; no files, no rich attachments, no background processing; every client pays for SQL fluency. |
| A vector-store RAG | Retrieval only: no structure, no writes with validation, no graph, no lifecycle, no exact lookups. |
| A local search engine over files (e.g. qmd) | Excellent fuzzy retrieval over documents, but documents are the unit: no kinds, fields, links, filters, facets or writes. a2kay aims to match its retrieval quality and add the structure. |

## Principles

- **Files are the truth; everything else is derived** and rebuilt, never repaired.
- **The agent sees the domain, not the storage**: entities, fields, links, kinds.
- **Loud, not silent**: a wrong name, field or value is refused with the valid ones.
- **Cheap to carry**: the tool surface is budgeted in bytes, because every session pays for it.
- **Measured**: a cold-agent benchmark of everyday questions runs in CI, so the surface is judged
  by whether an agent can answer in one call.

## Where it is going

- Kinds an agent can create and change on its own, with the same validation as entities.
- Retrieval at least as good as the best local search engines: multilingual embeddings, query
  rewriting, a reranker, entity-aware chunks and graph-aware expansion, each proven by a
  ranking-quality benchmark.
- A privacy model: sensitive entities hidden unless asked for, and restricted ones only with the
  owner's approval.
- A web UI over the same verbs.
