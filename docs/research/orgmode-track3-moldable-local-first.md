# Track 3: moldable + local-first systems, concurrent human + agent editing

Question: humans edit the same typed-entity files (markdown + YAML frontmatter) through a web UI that
agents edit over MCP. What is the simplest design that never clobbers, and what does each heavier
option buy and cost?

Verification key: [F] fetched and read this session; [K] from memory, unverified; [R] read in this repo.

## 0. What a2kay already has [R]

Most of the "simplest design" exists. A web UI is a second client of it, not a new mechanism.

| Piece | Where | State |
|---|---|---|
| Content-hash version token on every read (SHA-256 of canonicalized file, 8 hex) | `src/a2kay/core/version.py` | shipped (ADR 0020) |
| Canonical form: sorted frontmatter keys, LF, one trailing newline | same | shipped |
| Checked write: recompute hash right before write, refuse on mismatch, `version_conflict` carries the current entity | same + `routers/entity.py` `update` | shipped |
| Field-level patch (`fields`, add/remove set members, null removes) | `routers/entity.py` | shipped |
| Body patch by exact `old_string`/`new_string`, all-or-none, unique unless `replace_all` | `edits` arg | shipped |
| `force` escape hatch; `~part` partial-read tokens (stale if entity changed) | `_entity_helpers.py` | shipped |
| Membership-only changes need no version | `update` docstring | shipped |
| Write lock around read-check-write (`self._store.write()`) | `entity.py` | shipped |
| Projection state excluded from the hash so server-side writes do not self-conflict | `version._blind` | shipped |
| Reconciler: external on-disk edit detected by content-hash mismatch against the index | `services/reconciler.py` | shipped |

Gap: files edited outside the API (Obsidian, vim, git pull) are only detected after the fact by the
reconciler. The checked write still protects the API path, because the hash is recomputed from the
file on disk at write time, not from the index.

## 1. Simplest design that cannot clobber (recommended core)

Optimistic concurrency on the file hash, with the API as the only writer.

1. Read returns `{entity, version}`. The UI keeps the version beside its form state. [R]
2. Save sends only what the human changed (field patch, or body edit), plus `version`. [R]
3. Server, under the write lock: recompute the hash, compare, apply patch, write atomically
   (temp file + rename), return the new entity + version. [R]
4. On `version_conflict`: the server returns the current entity. The UI **rebases**: diff the
   user's draft against the base it started from, replay the changed fields onto the current entity.
   - Disjoint fields: auto-apply, retry once with the new version. This is the common case, because
     agents mostly touch different fields than a human is editing.
   - Same field changed on both sides: show both values, human picks. No silent winner.
   - Body: three-way merge (section 3). Fall back to a side-by-side pick.
5. Never `force` from the UI by default. `force` stays an explicit "overwrite theirs" button.

Why field patches beat whole-file writes here: a whole-file write forces any intervening change by the
other party to conflict. A patch conflicts only when the patched fields' values moved. a2kay can go one
step further than today: make the conflict test per touched field (compare the base value of each field
the patch names), so a stale version token with disjoint fields is not a conflict at all. [design idea,
not in repo; ADR 0020 says a stale token is refused whole]

Cost: UI must hold a base copy and implement the rebase. About 100 lines of client logic; no new
infrastructure, no new dependency.

HTTP framing [K]: this is `ETag` + `If-Match` + 412 Precondition Failed (RFC 9110 sec 13.1.1). If the
web UI is a REST/JSON layer, use that vocabulary: `ETag: "<version>"`, `If-Match` on PUT/PATCH,
JSON Merge Patch (RFC 7396) or JSON Patch (RFC 6902) for field patches. a2kay's `version` is already
the etag.

## 2. Human-side editing surface: round-trip to markdown + frontmatter

Pattern: the UI is a **form for frontmatter** (typed fields from the ontology) plus an **editor for the
body only**. Frontmatter never goes through a rich-text editor. This removes the hardest round-trip
problem and matches the patch API.

| Editor | Model | Markdown round-trip | Collab path | Verdict for body |
|---|---|---|---|---|
| CodeMirror 6 | plain text buffer | none needed: it edits the markdown text itself; lossless by construction | Yjs binding exists (y-codemirror.next) [F via docs.yjs.dev list] | lowest risk, no round-trip loss, human sees raw markdown |
| ProseMirror | schema-typed tree, immutable nodes, transactions | separate `prosemirror-markdown` package [K]; lossy outside the schema | built-in `collab` module: central authority orders steps, rejected clients rebase [F https://prosemirror.net/docs/guide/] | strong, but you own the schema and the markdown mapping |
| Tiptap (on ProseMirror) | JSON doc | markdown extension: MarkedJS parse, render handlers serialize; docs call it an "early release", no comments, tables limited to one child per cell [F https://tiptap.dev/docs/editor/markdown] | Yjs via Tiptap | convenient, but young markdown layer |
| Lexical | node tree | `@lexical/markdown` transformers; docs admit edge cases (emphasis next to punctuation, runs of 3+ markers, whitespace) differ across readers [F https://lexical.dev/docs/packages/lexical-markdown] | Yjs binding exists [K] (the Yjs page does not list it [F]) | same lossy class |

Key fact: every WYSIWYG option re-serializes the whole body, so a human opening and saving an entity
can rewrite markdown the agent wrote (list markers, emphasis style, escapes, table padding), even with
no content change. Effects: noisy diffs, hash change with no semantic change, false conflicts with an
agent edit. Mitigations, cheapest first:

- Serialize only if the document changed in the editor (dirty flag); never on open/close.
- Round-trip-test the serializer against the existing vault (parse -> serialize -> compare); gate the
  editor on the fraction that is byte-stable. [design idea]
- Or use CodeMirror on raw markdown and render preview beside it. Zero round-trip loss.

## 3. Merging the body: three-way merge

When a conflict hits the body, there is a common ancestor available for free: the version the UI read.

- Keep `base` text client-side (or server-side by version key for a short TTL).
- `diff3` / `git merge-file` style three-way merge on lines (or on paragraphs for prose) [K].
  Non-overlapping hunks merge; overlapping hunks produce conflict markers to resolve.
- JS: `node-diff3` or `diff-match-patch` (fuzzy patch) [K, not verified this session].
- Better granularity for prose: split body into blocks (paragraph/heading/list item), merge by block
  identity. Agents' `edits` API already operates at exact-substring level, so most agent edits are small.
- Git itself treats files as opaque text lines: strong on offline/control, weak on fine-grained
  real-time merge [F https://www.inkandswitch.com/essay/local-first/].

Cost: moderate. Needs ancestor retention and a conflict UI. Benefit: converts most body conflicts into
silent merges without new data structures.

## 4. Heavier option A: CRDT text/doc (Yjs, Automerge, Peritext)

| Item | What it buys | What it costs |
|---|---|---|
| Yjs [F https://docs.yjs.dev/] | Shared types that merge concurrently without conflict; bindings for ProseMirror, Tiptap, Monaco, Quill, CodeMirror, Remirror; transport-agnostic providers; persistence providers | The CRDT doc becomes source of truth, the markdown file becomes a projection. Need a sync server/provider, a doc store, and a bridge CRDT -> file. Doc size/GC not covered on the page [F]. |
| Automerge [F https://automerge.org/docs/hello/] | Merges "complex file formats" automatically, history, branches, network-agnostic; Rust core + WASM; JSON-like data model fits frontmatter well | Same inversion of truth. Ink & Switch themselves report performance issues with large histories and say it does not fully meet local-first ideals [F https://www.inkandswitch.com/essay/local-first/]. |
| Peritext [F https://www.inkandswitch.com/peritext/] | Correct merge of concurrent formatting (bold/italic/links/comments) in rich text | Research prototype: inline marks only, no headings/lists/tables, not integrated in Automerge, unoptimized (each char an object, all tombstones kept). Not usable for a markdown body today. |

What a CRDT does NOT fix [F, local-first essay]: concurrent writes to the same property of the same
object still conflict (the CRDT keeps both values for resolution); history grows; CRDTs do not define
transport. For typed entities, most of the conflict risk is **same-field** conflicts, which a CRDT turns
into LWW or multi-value, not into the right answer. The semantic win exists only for long prose bodies
edited live at the same moment.

Fit with a2kay: agents write via discrete MCP calls (seconds to minutes apart, not keystrokes), humans
edit in short sessions. Real-time character-level co-editing is not the workload. Also: the vault is
plain files that must stay editable in Obsidian/git; a CRDT store breaks "the file is the truth"
(local-first ideals 5 and 7, longevity and ownership [F essay]) unless the file is regenerated, which
means two sources of truth.

## 5. Heavier option B: ProseMirror central-authority collab

Server orders steps; clients rebase rejected steps [F https://prosemirror.net/docs/guide/]. Simpler than a
CRDT (no tombstones), but still needs a long-lived server doc per open entity, a step log, and an
agent adapter that expresses MCP `edits` as ProseMirror steps. It buys live cursors and character-level
merging in the body. Costs an always-on collaboration service and ties the body editor to ProseMirror.

## 6. Heavier option C: locks / leases / draft branches

| Option | Buys | Costs |
|---|---|---|
| Advisory lock/lease on entity ("human editing, 5 min") that agents see and respect | No conflicts by construction while held | Agents blocked or queued; stale locks; humans forget; agent must handle "locked" refusal. Cheap to build, bad UX under long sessions. |
| Draft/proposal layer: agent writes land as pending proposals, human accepts | Human always wins; reviewable | Doubles the write path; a2kay already has review semantics for some kinds [R]. Overkill for all fields. |
| Git branch per editor, merge via git | Full history, real three-way merge, offline | Merge conflict UX, git plumbing in the hot path. Git is weak at fine-grained collab [F essay]. |

## 7. Moldable development lens (Glamorous Toolkit)

[F https://gtoolkit.com/] Moldable development: build small, specific tools/views attached to the
object, several views per object, started from a specific question; deterministic tools over AI
summaries. Relevance to a2kay is on the **view** side, not the concurrency side:

- Per-kind custom views fit "entity types with ontology": one generic form from schema, plus optional
  per-kind panels (timeline for `conversation`, relation graph for `person`). Same read model the agent
  uses; the human view is just another projection.
- Does not address concurrent editing. GT objects live in one image; no lesson on merge.
- Action: let the ontology declare field widgets; do not hand-build UI per kind. [design idea]

## 8. Options compared

| Option | Clobber-safe? | New infra | Human UX | Agent UX | Cost |
|---|---|---|---|---|---|
| Whole-file write, last-writer-wins | no | none | simple | simple | trivial, unsafe |
| **Hash token + field patch + rebase (1)** | yes, refuses or merges | none | good; conflict dialog rare | already works | low |
| 1 + three-way body merge (3) | yes; fewer body conflicts | none | very good | unchanged | low-moderate |
| Locks (6) | yes | lock table | blocking | must handle refusal | low, annoying |
| ProseMirror collab (5) | yes | collab server | live co-edit | needs adapter | high |
| Yjs/Automerge as truth (4) | converges, not always correctly | sync server + store | best live | needs adapter | high, two truths |
| Peritext | n/a | n/a | n/a | n/a | not production-ready |

## 9. Recommendation for a2kay

**Do option 1, then add the three-way body merge when a real body conflict is seen. Nothing heavier.**

1. The web UI is a second client of the existing `read`/`update` contract. Same `version`, same
   `version_conflict`, same field patch and `edits`. [R] No new write path, so no new invariant to hold.
2. Frontmatter edited as a typed form from the ontology; body edited in CodeMirror 6 on raw markdown
   first (zero round-trip loss, no serializer to trust). Revisit a WYSIWYG layer (Tiptap or ProseMirror)
   only after a byte-stability test against the real vault passes.
3. UI sends patches, not whole files; it keeps the base entity to rebase on conflict: disjoint fields
   auto-retry once, same-field shows both values.
4. Make the stale-token check per field where the patch names fields. Today a stale token refuses the
   whole write; per-field basing would remove most human-visible conflicts. Needs an ADR amendment to
   0020 (grill first). Alternative if refused: keep the whole-token check and let the client rebase.
5. Dirty-flag serialization so merely opening an entity never rewrites it.
6. Add `ETag`/`If-Match`/412 vocabulary at the HTTP edge only if the UI uses REST; map to `version`.
7. Test as scenarios in the existing entity feature files: agent patches field A while the UI saves
   field B (merges); both patch field A (conflict carries current); agent `edits` body while the UI
   saves body (three-way or conflict). `@bug`-style sibling coverage: every verb that takes `version`.

Why: the workload is low-frequency discrete writes from two actors, not keystroke-level co-editing.
Optimistic concurrency covers it with no new service, keeps the markdown file the single source of
truth (longevity/ownership ideals [F essay]), and reuses code that already shipped.

## 10. Options refused, with reasons

| Refused | Reason |
|---|---|
| Yjs or Automerge as source of truth | Inverts truth: file becomes a projection, two truths, sync server, history growth [F essay]. Does not fix same-field conflicts. Solves live typing, which is not the workload. |
| Peritext | Prototype: inline marks only, no blocks, no Automerge integration [F]. |
| ProseMirror collab server | Always-on step server per open doc for a rare conflict; couples body editor to ProseMirror. |
| WYSIWYG body editor first (Tiptap/Lexical markdown) | Lossy round-trip: Tiptap markdown is "early release" [F]; Lexical documents edge cases [F]. Risk of silent rewrites of agent text. Defer behind the byte-stability test. |
| Edit frontmatter through a rich-text editor | Frontmatter is typed data, not text; a form with the schema is the safer surface. |
| Advisory locks | Blocks agents, stale-lock failure mode, adds a refusal path every agent must learn. |
| Draft branches / git merge in the hot path | Heavy plumbing; git is weak at fine-grained merge [F]. |
| Default `force` from UI | Reintroduces clobbering; keep it an explicit button. |
| Whole-file PUT from the UI | Turns every intervening agent edit into a conflict; loses field-level merge. |

## 11. Unverified / open

- RFC 9110 / 7396 / 6902 citations, `prosemirror-markdown`, `node-diff3`, y-codemirror.next, Lexical-Yjs: [K], not fetched.
- Automerge text/rich-text docs and Yjs GC/size behaviour not read this session.
- No measurement yet of how byte-stable the real vault is under a markdown parse/serialize round trip.
- The per-field conflict check (rec. 4) is a design idea; ADR 0020 and `_require_version` would need reading in full before amending.

## Sources

- https://www.inkandswitch.com/essay/local-first/ [F]
- https://www.inkandswitch.com/peritext/ [F]
- https://gtoolkit.com/ [F]
- https://prosemirror.net/docs/guide/ [F]
- https://docs.yjs.dev/ [F]
- https://automerge.org/docs/hello/ [F]
- https://tiptap.dev/docs/editor/markdown [F]
- https://lexical.dev/docs/packages/lexical-markdown [F]
- Repo: `src/a2kay/core/version.py`, `src/a2kay/routers/entity.py`, `src/a2kay/routers/_entity_helpers.py`, `src/a2kay/services/reconciler.py` [R]
