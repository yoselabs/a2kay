# Track 2: plain-text niches, one sharp idea each

Scope: what small plain-text / small-tool systems teach a2kay (typed entities in markdown+YAML,
agents over MCP, humans via web UI).
Evidence tags: [V] fetched from primary source this session; [K] from prior knowledge, unverified here.
Several sources 404/503'd (taskwarrior.org design docs, tiddlywiki.com, fed.wiki, beancount docs);
claims resting on them are [K].

## Summary table

| system | sharp idea | unit | a2kay lesson |
|---|---|---|---|
| hledger/ledger | the file is truth; a checker enforces invariants on it | transaction | `check`-style invariants + assertions in-file |
| Beancount | stricter hledger: declare everything, plugins, query lang | directive | declared vocab, strict mode, plugin hooks |
| todo.txt | one line = one record, grammar tiny enough to type | line | human-typable inline grammar, `key:value` escape hatch |
| Taskwarrior | UDAs: user-declared typed fields on a fixed core; op-log sync | task | declared typed fields, orphan-tolerance, op log |
| TiddlyWiki | everything is a tiddler: atomic, fielded, filter-addressable | tiddler | fields + filter language as the one query surface |
| Smallest Federated Wiki | page = JSON with a journal of actions; fork, don't overwrite | page+journal | action log per entity = merge/audit/undo |
| jrnl | append-only timestamped entries, tags inline | entry | capture without choosing a type |
| Notational Velocity | search box and create box are the same box | note | find-or-create UX |
| Zettelkasten (Luhmann) | address = position in a branch (folgezettel), links are the structure | card | stable ids + links beat folders |
| Workflowy/Dynalist | one outline, zoom into any node, node = page | bullet | one tree view over typed items |

## 1. hledger / ledger

- Sharp idea: plain-text journal is the database; a separate tool re-derives every report and
  REFUSES files that violate declared truths. [V] https://hledger.org/hledger.html
- Format [V]: transaction = date, optional status/code/description; indented posting lines
  with account + amount; amounts must net to zero, one amount may be blank (inferred).
  Balance assertion `=` after a posting checks an expected balance at that point in date order;
  `==` forbids other commodities, `=*` includes subaccounts. `check` runs validations;
  strict mode (`-s`) requires `account` / `commodity` / `tag` declarations. `include` composes files.
  CSV import is a rules file (`file.csv.rules`) mapping records to transactions.
  Tags are `name:value` in comments on transaction/posting/account, queryable `tag:`.
- Why geeks love it: diffable, greppable, git history IS the audit trail, no vendor, reports
  are recomputed so they can't drift from the file.
- Breaks: terrible for non-geeks (no GUI edit loop), parse errors are the only feedback for
  hand edits, multi-file balance assertions only work in an include hierarchy [V].
  Whole-file reparse every run (fine at 10^5 txns, [K] slows beyond).
- Teaches a2kay:
  - Invariants live next to the data and run as a command (`a2kay check`), separate from write
    paths. Humans editing the file bypass any write-time validation; a checker is the only
    defence. a2kay already has `graph validate_vault`; extend it toward declared assertions.
  - Balance assertion = a checkpoint a human or agent writes saying "I believe this is true now";
    failure pinpoints the stale edit. Analog: `assert: {status: open}` or a `verified_on` field.
  - Strict mode as opt-in: undeclared tag/type is an error in strict, tolerated otherwise.
  - Import via declarative rules file, not code.

## 2. Beancount

- Sharp idea: same double-entry, but a fixed small directive set (`open`, `close`, `balance`,
  `price`, `note`, `document`...) and a Python plugin pipeline over the parsed entries;
  BQL (`bean-query`) SQL-like query. [K] (docs page 404'd)
- Why loved: strict grammar = good tooling (Fava web UI exists), one source of truth.
- Breaks: stricter than most people tolerate; Fava is read-heavy, edits go to a text editor with
  a source-line editor in Fava [K].
- Teaches: Fava is the closest precedent for "human web UI over a plain-text store":
  it edits by opening the SOURCE text of one entry with the line range, saves, reparses.
  Round-trip safety comes from not re-serialising the whole file. a2kay's `yaml-merge`
  (preserve author comments) is the same instinct. Declared-before-use (`open` account) is the
  ontology file's job.

## 3. todo.txt

- Sharp idea: the whole schema fits in one screen, and the grammar is positional + sigils.
  [V] https://github.com/todotxt/todo.txt
- Format [V]: `(A)` priority first if present; optional creation date `YYYY-MM-DD`; done = lowercase
  `x ` prefix (+ completion date), lowercase so done lines sort last; `+project`, `@context`
  anywhere, case-sensitive; extension `key:value` (no whitespace in either, no colons in key),
  e.g. `due:2010-01-02`.
- Why loved: works in any editor, phone, Dropbox; dozens of independent clients (spec is a
  contract, not a tool).
- Breaks: no ids (identity = line text, so edits and renames break references), no multi-line
  body, no relationships beyond tags, `key:value` has no types or declared vocabulary,
  merge conflicts on line-sorted files.
- Teaches: (a) the `key:value` escape hatch is the cheapest extensibility there is and a2kay's
  frontmatter already is it; (b) NO ID = the failure mode. a2kay's `type/id` is correct, never
  derive identity from content; (c) a 1-line capture grammar (`+project @ctx due:`) is
  worth offering as quick-add in the web UI and to agents as a short string form.

## 4. Taskwarrior (+ TaskChampion)

- Sharp idea: fixed core attributes + UDAs (user-defined attributes) that become first-class
  without code, and (v3) a replicated operation log. [V] https://taskwarrior.org/docs/udas/
  [V] https://gothenburgbitfactory.org/taskchampion/
- UDA [V]: declared in config with type (`string`, `numeric`, `date`, `duration`, `uuid`), label,
  optional allowed values and default; string UDA with allowed list REJECTS other values; removing
  the config leaves ORPHAN data that is kept but only editable via `edit` (blank-out).
- TaskChampion [V]: Rust/C API, each app holds a replica, replicas sync via a task server,
  spec covers tasks and sync, snapshots, encryption. Op-log detail: [K] (ops are
  create/update/delete per uuid; conflicts resolved by rebasing ops) -- not verified here.
- Urgency formula [K]: weighted sum over fields (priority, due proximity, tags, age) with
  user-tunable coefficients; a computed, ranked view rather than stored status.
- Why loved: scriptable, `task export` JSON, contexts as saved filters, reports are config.
- Breaks: 3.0 moved off plain text (SQLite) [K], so no grep/git story; sync server is another
  moving part; UDA config in a separate file drifts from data (orphans).
- Teaches a2kay:
  - UDA orphan policy is exactly the "unknown frontmatter key" question: keep, don't drop, surface
    it. (a2kay's own history: an unknown key raised TypeError and a flag was silently dropped.)
  - Enumerated string fields with allowed values enforced at write, tolerated at read.
  - Computed rank (urgency) as a view over stored fields, not a stored field.
  - Saved filters ("contexts") as named, shareable queries for agent and human.

## 5. TiddlyWiki

- Sharp idea: the tiddler (a titled bag of fields; `text` is just one field) is the single atom,
  and a filter expression language (`[tag[x]sort[title]]`) addresses and drives everything,
  including UI rendering via transclusion. [K] (site would not load; v5.4.1 per [V] page title:
  "a non-linear personal web notebook")
- Format [K]: single HTML file with tiddlers embedded as JSON/DIV store, or Node server writing one
  `.tid` file per tiddler: header lines `field: value`, blank line, body. Very close to a2kay's
  frontmatter+body.
- Why loved: one file you can email, hackable by users from inside, plugins are tiddlers.
- Breaks: the filter/wikitext DSL is hard to learn; UI-as-data makes upgrades fragile; single-file
  mode does not diff or merge; no schema, so fields drift (`tags` vs `tag`).
- Teaches: (a) typed entity = tiddler with a `type`/`tags` field; fine. (b) one filter language
  reused for list views, relations, and UI widgets is the strongest idea here. a2kay's `find`
  should be the same expression the web UI saved-views use. (c) Do NOT put UI logic into the data.

## 6. Smallest Federated Wiki (fedwiki)

- Sharp idea: a page is a JSON doc with `story` (current content) and `journal` (list of actions
  that produced it: add/edit/move/remove/fork/create). You never overwrite another's page,
  you FORK it; the client fetches a "neighborhood" of pages from other servers. [V partial]
  https://github.com/WardCunningham/Smallest-Federated-Wiki: "federated sharing, drag
  refactoring and data visualization"; server manages page storage and peer collaboration.
  Journal/fork shape: [K].
- Why loved: provenance is built in, no central authority, drag-to-refactor moves items between pages.
- Breaks: small community, original repo archived (read-only, development moved to fedwiki org) [V];
  federation complexity is unused by single-owner setups.
- Teaches a2kay: this is the strongest fit for human+agent co-editing. Each entity carries (or has
  beside it) an append-only action list with actor (`human:web`, `agent:claude`). Gives: audit, undo,
  "what did the agent change since I looked", and conflict detection by journal position
  (optimistic concurrency), without CRDTs. Fork-not-overwrite = agent proposes a patch entity
  the human accepts.

## 7. jrnl

- Sharp idea: capture is a command with natural-language date; entries are append-only text.
  [V] https://github.com/jrnl-org/jrnl : plain-text file; each entry = bracketed timestamp, title
  (up to first `.?!`), body; optional AES encryption; multiple journals; external editor.
  Tags `@tag` [K].
- Breaks [V-ish]: no ids; title heuristic (first sentence) is fragile; one big file per journal.
- Teaches: timestamp-as-identity works for logs/events but not for entities. Natural-language
  date parsing (`yesterday:`) is a cheap UX win for agent and human input. Title-from-first-sentence
  is a fragile derivation: do not copy.

## 8. Notational Velocity

- Sharp idea: ONE box = search + create. Typing filters notes incrementally; if no match, Enter
  creates a note with that title; no save button. [V] https://notational.net/
- Why loved: zero decisions before capture; dedup by construction (you see the existing note).
- Breaks: title is the key (rename = identity change); fine for notes, wrong for typed entities
  needing required fields.
- Teaches: web UI primary action = find-or-create with live results. This directly prevents the
  duplicate-entity problem agents also have (agent should `find` before `create`; UI enforces it
  visually). Autosave with a visible "saved/conflict" state.

## 9. Zettelkasten (Luhmann folgezettel, Zettelkasten.de variants) [K]

- Sharp idea: identity = a stable address (Luhmann `21/3d7`, or timestamp id `202611201430`);
  structure emerges from links, not folders; one idea per card.
- Variants: Luhmann branching ids; Zettelkasten.de timestamp ids + `[[id]]` links; Obsidian-style
  titles as links.
- Breaks: hand-maintained structure notes decay; link rot on rename if id = title; no types,
  everything is "a note" so retrieval relies on discipline.
- Teaches: stable opaque id plus title separate = survives rename (a2kay does this). Backlinks as a
  computed view. Atomicity guideline helps agents: one claim per entity makes diffs small.
  Folgezettel (hierarchy in the id) is worth refusing: encodes mutable structure into identity.

## 10. Workflowy / Dynalist [K]

- Sharp idea: one infinite outline; any bullet can be zoomed into and becomes a page; mirrors/
  transclusion; keyboard-only. Minimal feature set is the product.
- Breaks: everything is an untyped bullet; export is lossy OPML/text; query is weak (tags + search).
- Teaches: a tree/zoom view is the most natural web-UI skin for human editing of nested
  entities and relations; one component (outline) covering many types beats a form per type
  for quick edits, with typed forms as the detail view. Keep bullets as a VIEW, not storage.

## Cross-cutting patterns

| pattern | seen in | a2kay status |
|---|---|---|
| checker separate from writer | hledger, Beancount | `validate_vault` exists; not declarative per type |
| declared vocabulary, strict opt-in | hledger `-s`, Beancount `open`, UDA allowed values | ontology exists; check strict-mode toggle |
| unknown field kept as orphan | Taskwarrior | verify behaviour; see TypeError history in CLAUDE.md |
| action journal per record | fedwiki, Taskwarrior ops | absent for entities (git only) |
| edit source span, don't reserialise | Fava, comment-preserving yaml-merge | in place |
| find-or-create single box | Notational Velocity | check web UI plan |
| one filter language everywhere | TiddlyWiki, Taskwarrior filters | `find` only; saved views TBD |
| inline capture grammar | todo.txt, jrnl | absent |

## Ranked: ideas to steal

1. Per-entity action journal with actor and revision (fedwiki, Taskwarrior ops).
   - Without it: when a human and an agent edit the same entity, the later write silently wins;
     no "what changed since I looked", no undo, no way to tell agent edits from human ones.
   - Shape: append-only sidecar or frontmatter `rev` + store-side log; web save sends the `rev` it
     read, refused on mismatch (optimistic concurrency). Cheapest first step: just `rev` + 409.
2. Declarative invariants run by a checker, with in-file assertions (hledger `check`/balances).
   - Without it: hand edits and web edits that break a type's rules are found only when a read
     fails; agents trust bad data. Per-type required fields, allowed enum values, link targets exist.
3. Typed declared fields with enum values enforced at write, orphans kept at read (Taskwarrior UDA).
   - Without it: the web form cannot render the right widget per field; agent writes typo'd values
     (`stauts`) that vanish or error. The ontology should be the single source for form, MCP
     schema, and checker.
4. Find-or-create single box (Notational Velocity).
   - Without it: duplicate entities from both humans and agents; the UI needs an extra "is this a
     dup?" step.
5. One filter expression language shared by `find`, saved views, and UI lists (TiddlyWiki,
   Taskwarrior contexts).
   - Without it: web UI invents its own query syntax and drifts from what agents can ask.
6. Edit-by-source-span with comment-preserving round trip (Fava, yaml-merge).
   - Without it: web saves rewrite YAML and destroy the owner's comments/ordering, which is the
     first thing hand-editors notice. Already partly covered; keep as a test-level guarantee.
7. Short capture grammar (todo.txt `+project @ctx key:value`, jrnl natural dates).
   - Without it: quick-add needs a full form; lowest priority, a UI nicety.

## Ranked: ideas to refuse

| idea | verdict | reason |
|---|---|---|
| identity = line text / title (todo.txt, NV, jrnl title heuristic) | refuse | rename breaks every reference; a2kay `type/id` already beats it |
| folgezettel (structure in id) | refuse | mutable hierarchy baked into immutable identity |
| UI logic stored as data (TiddlyWiki) | refuse | upgrades and agents both parse UI noise; data stays domain-only |
| single big file store (TiddlyWiki single-file, jrnl, hledger journal) | refuse | per-entity files are what give git diffs, locking granularity, partial agent reads |
| federation / peer neighbourhoods (fedwiki) | refuse now | single owner; take only the journal idea, not the network |
| non-text storage for core data (Taskwarrior 3 SQLite [K]) | refuse as primary | kills grep, git, hand repair; an index is fine, truth stays text |
| bespoke DSL for queries/templates (TiddlyWiki wikitext) | refuse | steep learning curve for humans, uncheckable by agents; use plain filter fields |
| outline/bullet as storage (Workflowy) | refuse as storage | everything becomes untyped; use as a view only |

## Open / unverified

- Taskwarrior op-log conflict semantics, urgency formula: [K], re-check at gothenburgbitfactory.org/taskchampion.
- fedwiki page JSON schema: confirm at https://github.com/fedwiki (was not reachable).
- Beancount directive list, BQL: confirm at https://beancount.github.io/docs/.
- Fava source-edit mechanism: [K], confirm in its repo before relying on it.
