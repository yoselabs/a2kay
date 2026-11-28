# Track 1: outliners and typed-note systems (research for a2kay web editor)

Date: 2026-11-20. Method: official docs fetched this session; anything not confirmed from a fetched page is marked **unverified**.
Question: what do these systems teach a2kay about a web UI where humans edit typed entities (markdown + YAML frontmatter) that agents also read and write over MCP?

## 1. Comparison

| | Org mode | org-roam | Logseq (file graph / DB) | Tana | Obsidian |
|---|---|---|---|---|---|
| Unit | headline (tree node) | headline or file with `ID` | block (file) / node (DB) | node | note (file) |
| Storage | plain text `.org` | plain text + SQLite cache | md files (OG) / SQLite (DB) | hosted DB (unverified) | plain md + YAML |
| Typing | none enforced; `_ALL` allowed-value lists | none beyond Org | none (OG) / typed properties (DB) | supertags with fields | per-name property types, vault-wide |
| Views | agenda, match, column view | Org's + backlink buffer | queries | table/search nodes | Dataview, Bases |
| Human editor | Emacs buffer | Emacs buffer | outliner UI | outliner UI | md editor + Properties panel |
| Collaboration | weak (text + git) | weak | paid RTC sync (DB version) | cloud, multi-user (unverified detail) | none built in for live editing (see forum link, unverified) |

## 2. Emacs org mode

- **Core idea:** one plain-text outline. A headline carries TODO state, tags, a property drawer, planning timestamps and body. Everything else (agenda, tables, code) is computed from that tree.
- **Powerful:**
  - Property drawer is a per-node key/value store: `:PROPERTIES:` below the headline, one `:Key: value` per line, keys case-insensitive. ([Property syntax](https://orgmode.org/manual/Property-Syntax.html))
  - Inheritance is a first-class mechanism: file-level `#+PROPERTY`, buffer-top drawers, `org-use-property-inheritance`, and the `+` suffix to append to an inherited value. Same source.
  - Agenda is a computed, read-only view over many files: selects (TODO / time-stamped / tag-matched entries), sorts, and lets you jump to the source and edit remotely. Saved queries are "custom views". ([Agenda views](https://orgmode.org/manual/Agenda-Views.html))
  - Babel: `#+BEGIN_SRC` blocks inside the document, evaluable. ([Babel](https://orgmode.org/manual/Working-with-Source-Code.html)) Header args and security details not read; **unverified**.
  - Capture templates for low-friction entry, plus refile and archive. The manual's capture index page only introduces them ([Capture](https://orgmode.org/manual/Capture.html)); mechanics **unverified** from this session.
- **Fails:**
  - No formal spec. Worg's "Org Syntax" says it describes syntax "as it is currently read by its parser (`org-element.el`)"; it is a description of one implementation, with informal patterns and no formal grammar. ([Org Syntax](https://orgmode.org/worg/dev/org-syntax.html))
  - No type system. The manual page states no type system or validation; `Xyz_ALL` only lists allowed values for completion/cycling. Multiple values only via `+` suffix; repeating a key without `+` gives "undefined results" (property syntax page).
  - Collaboration: a 2012 org mailing-list thread says Org will not spread through a team because it is not real-time collaborative ([list.orgmode.org](https://list.orgmode.org/87txrcxq14.fsf@bzg.ath.cx/T/)). The colorg project page says it is "not yet usable" ([github.com/pinard/ColOrg](https://github.com/pinard/ColOrg)). crdt.el exists for Emacs-only sessions ([github.com/zaeph/crdt.el](https://github.com/zaeph/crdt.el)). Current state beyond these: **unverified**.
  - Editing needs Emacs. Whole headline subtrees are one text region, so concurrent edits conflict as text.
- **Storage:** plain text, tree by asterisk count.
- **Human editing:** keyboard-driven buffer; structure edits (promote/demote, move subtree, cycle TODO, set property by completion) are commands, not forms.
- **Typed data:** properties are strings; meaning lives in conventions and elisp. The agenda "match" view queries tags, properties and TODO state.

## 3. org-roam

- **Core idea:** Roam-style linked notes on top of Org. A node is "any headline or top level file with an ID"; links are Org `id:` links. ([manual](https://www.orgroam.com/manual.html))
- **Powerful:** the clean two-representation design. Plain text for humans, a SQLite database (via emacsql) crawled from `org-roam-directory` for backlinks, link graph and fast queries. The manual describes the database as a cache; notes stay usable without org-roam (same page, paraphrased by the fetch tool).
- **Fails (stated limits):**
  - `#+filetags` are inherited by every headline in the file; no selective inheritance.
  - Unlinked-references scan is slow and off by default.
  - Frequent saves on large files are slow.
  - Metadata such as headline text sits in the DB as plain text, so encrypting notes alone does not protect it.
  - Extensions are not guaranteed to survive changes.
- **Storage:** `.org` files are the truth; DB is a rebuildable index.
- **Human editing:** Emacs only.
- **Typed data:** none; inherits Org's property drawer. Identity is the explicit `ID` property, not the path.

## 4. Logseq

- **Core idea:** block-based outliner; every bullet is addressable. Two products now: file graph ("OG", markdown files) and DB version (keeps the Logseq name). ([db-version doc](https://raw.githubusercontent.com/logseq/docs/master/db-version.md))
- **Powerful (DB version):**
  - Tags are classes: a tag may extend parent tags, defines tag properties inherited by every tagged node.
  - Properties are typed: Text, Number, Date, DateTime, Checkbox, Url, Node (Node can be restricted to nodes with specific tags). They have multiple values, choices, defaults and a UI position.
  - Same doc says number properties are stored as real numbers, unlike file graphs.
- **Fails:**
  - DB version is beta; the doc dated 2026-04-28 says it can lose data and EDN export is "not yet recommended as the only means to backup."
  - DB graphs do not edit markdown files directly. Markdown export is one-way and drops block properties. Two-way md sync is "in active development", not shipped (search summary, secondary: [forum](https://discuss.logseq.com/t/logseq-og-markdown-vs-logseq-db-sqlite/34608)).
  - Its own MCP server cannot yet edit pages, tags or properties (db-version doc).
  - The community split into two products is a warning on migrating files to DB.
- **Storage:** OG = md files with `key:: value` properties (format details **unverified**; the docs page failed to fetch). DB = `db.sqlite`.
- **Human editing:** outliner with slash and `#tag` input; real-time collaboration through Logseq Sync (paid, can be self-hosted, needs encryption password).
- **Typed data:** strongest in the DB version, and it is exactly the loss of plain files that bought it.

## 5. Tana

- **Core idea:** every node can become a typed object through a supertag. "The node is the object rather than just being related to it." ([supertags](https://outliner.tana.inc/learn/features/supertags))
- **Powerful:**
  - Supertag defines fields (each field is a table column), default values, auto-init rules, and a content template. Optional fields are suggested only when needed.
  - `extend`: child supertag projects parent defaults; inherited content cannot be moved or deleted, but fields and defaults can be added or overridden.
  - The tag definition is itself a node, so schema is data and is editable in the same UI.
  - Tagged nodes automatically form a collection viewable as a table and queryable by search nodes.
  - Local MCP server runs inside the desktop app at `localhost:8262/mcp` with tools such as `list_tags` and `get_tag_schema` ([local-api-mcp](https://outliner.tana.inc/learn/features/local-api-mcp), via search result; alpha/Labs per search summary).
- **Fails:**
  - Hosted proprietary store; offline, export and portability **unverified** from this session (export format not read).
  - Hosted MCP is beta and paid (search summary).
  - Third-party Input API limits: 100 nodes per request, 1 request per second per token; the community wrapper says it is no longer maintained (search summary of [tim-mcdonnell/tana-mcp](https://github.com/tim-mcdonnell/tana-mcp)).
- **Human editing:** outliner; tag a node and the template appears; fields render as structured rows inside the outline.
- **Typed data:** best-in-class UX for schema-as-you-go, in a closed DB.

## 6. Obsidian

- **Core idea:** a folder of markdown; structure comes from YAML properties and plugins.
- **Properties:** types Text, List, Number, Checkbox, Date, Date & time, Tags. Stored as YAML at the top of the file. Type is per property name, vault-wide. No UI for nested properties (use source mode), no built-in bulk editing, no markdown in values. ([properties](https://obsidian.md/help/properties))
- **Dataview:** a live index plus query engine (DQL, inline DQL, JS). Indexes only specific data: implicit (tags, tasks, list items) and declared fields from frontmatter or inline `[key:: value]`. It only displays and calculates; it does not edit metadata (except ticking a task). Docs claim scale to "hundreds of thousands of annotated notes". ([Dataview docs](https://blacksmithgu.github.io/obsidian-dataview/)) Third-party plugin.
- **Bases:** core feature. Storage stays in local markdown files and their properties; view definitions live in a `.base` file or in a code block in a note. Layouts: table, list, cards, kanban, map. Formulas and filters exist; docs say you can "view, edit, sort, and filter" files and properties. Whether cells edit inline: the fetched page was unclear, **unverified**. ([Bases](https://obsidian.md/help/bases))
- **Fails:** typing is name-based, not entity-type-based (no "Person has these fields"), so no per-type schema; the same name has the same type everywhere. Live multi-user editing is not built in (**unverified**, forum thread only: [forum.obsidian.md](https://forum.obsidian.md/t/obsidian-sync-live-team-collaborative-editing/6058/37)).
- **Human editing:** markdown editor with a Properties panel; writing a bad value for a typed property is handled by the UI, not the file format.
- **Closest to a2kay:** same file shape (md + YAML), same "files are truth, index is derived" stance.

## 7. Patterns across all six

| Pattern | Evidence |
|---|---|
| Schema as data, edited in the same UI | Tana (tag definition is a node), Logseq DB (tag properties) |
| Plain text truth + derived DB index | org-roam, Dataview, Obsidian Bases |
| Typed fields cost you plain files when typing is strong | Logseq DB (no direct md editing, one-way export), Tana (hosted) |
| Computed views are read-only unless they edit through to the source | Org agenda (edits source), Dataview (display only) |
| Inheritance of defaults is wanted but a footgun | Org `+` and `_ALL`, org-roam filetags, Tana `extend` (cannot delete inherited) |
| Collaboration is the weak point of text-first tools | Org list threads, Obsidian forum; Logseq solved it only on the DB side |

## 8. Ideas a2kay should steal

| Idea | From | Why (one line) |
|---|---|---|
| Entity type definition is itself editable data, rendered as a form | Tana supertags | Human edits get fields, defaults and optional-field hints from the same schema agents see over MCP |
| Field set per entity type, rendered as typed inputs (date picker, select, entity ref) | Logseq DB typed properties, Tana | Kills free-text drift that Org `:Key: value` allows |
| Allowed-value lists as part of the field (choices, completion) | Org `_ALL`, Logseq choices | Cheap validation, and the UI gets a dropdown for free |
| Files remain truth, SQLite/index is a rebuildable cache | org-roam, Dataview | Matches a2kay already; web UI reads the index, writes files |
| Saved views (filter + sort + group + layout) stored as a file next to entities | Obsidian Bases `.base`, Org custom agenda | Humans get lists/boards; agents get the same view definition as a query |
| Views that edit through to source | Org agenda | Dataview's display-only limit is the usual complaint; editing in the view is what makes it a tool |
| Optional fields shown only on demand | Tana | Keeps forms short for sparse entities |
| Explicit stable identity separate from path | org-roam `ID` | Rename and move without breaking links; fits `type/id` |
| Quick-capture entry that creates a typed stub | Org capture | Low-friction entry for humans; agents already have `create` |
| Template applied on typing an entity | Tana supertag template | Defaults in one place |

## 9. Ideas to refuse

| Idea | From | Why (one line) |
|---|---|---|
| Replace files with a DB as truth | Logseq DB, Tana | Loses direct file edits, git history, and agents' ability to read files; Logseq's beta data-loss warning is the cost |
| Value types by property name, vault-wide | Obsidian | One name, one type everywhere cannot express per-entity-type schemas |
| Type-less string properties | Org drawers | Same drift problem a2kay wants a schema to remove |
| Own bespoke syntax with parser-defined grammar | Org | No spec means every tool re-implements it; stay on YAML + markdown |
| Inline `key:: value` fields in body text | Dataview, Logseq OG | Second place for data besides frontmatter; two readers, two truths |
| Headline-tree-as-the-document model | Org, Logseq, Tana | a2kay entities are file-per-entity; subtree edits conflict as text |
| Unrestricted inheritance of properties | Org, org-roam filetags | Surprising values and no selective override; use explicit `extend` with visible origin |
| Code-eval inside notes | Org Babel | Execution in stored content is a security surface for a shared store (Babel security notes **unverified** here) |
| Build a custom real-time CRDT for v1 | Org collaboration attempts (colorg "not yet usable") | Large cost; use last-writer-wins with version/etag check plus conflict message first |
| Plugin-defined indexes (Dataview-style opt-in indexing) | Dataview | Only "specific data" is queryable; a2kay should index the whole schema |

## 10. Open items (unverified)

- Logseq OG file property syntax and Tana export/offline behaviour: sources not fetched.
- Obsidian Bases inline cell editing and `.base` file schema: page did not say.
- Org capture/refile mechanics and Babel security guidance: manual subpages not read.
- Whether any maintained, real-time Org collaboration exists today: only 2012-13 threads found.
