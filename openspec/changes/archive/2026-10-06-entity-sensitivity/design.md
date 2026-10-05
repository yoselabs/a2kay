## Context

Research: `docs/research/mcp-feedback/01-privacy.md` (threat model T1–T5, option B) and the
decision record's item 4 (two levels; restricted behind MCP elicitation; a time-boxed unlock
as the fallback). This change is that note's phase 1, plus the opt-in and elicitation it
deferred to phase 2, because without them restricted material would be unreachable over MCP.

## Goals / Non-Goals

**Goals:** stop incidental exposure (T1) on every agent surface; record an agent's opt-in
(T2); put a human between a prompt-injected agent and restricted material (T3).

**Non-Goals:** disk, git, same-uid processes (T4) — a2kay is the only door for agents, not
for the disk. Per-token ceilings for a remote client (T5) — `Visibility.ceiling` is the hook.
The doctor checks that list restricted ids naming a person and normal entities that look
sensitive. Redacting inside prose: sensitive prose belongs in its own entity or field.

## Decisions

### D1. Levels are ranks; absent is normal

`normal = 0 < private = 1 < restricted = 2`. The vault spells only `private` and
`restricted`; `normal` is absence (one notion of absence: the field is left out, never written
as `normal`). SQL compares integers, so every filter is `level <= ?`.

### D2. Where a level comes from

- **Entity:** `sensitivity:` in its frontmatter (a base field every kind inherits).
- **Kind:** `sensitivity:` on the kind's declaration — the default for each entity of it.
- **Containment:** a node's effective level is `max(own, kind default, parent's effective)`.
  An inline item and a derived statement take their owner's effective level. Links never
  carry a level: a paper cited by a restricted research stays normal.
- **Field:** `sensitivity:` on a field declaration withholds that field's value from a read
  of an entity that is itself visible.

### D3. Graph: own and effective, re-derived after every pass

`node.sensitivity_own` is written at upsert (frontmatter mark, else kind default).
`node.sensitivity_eff` is derived after containment is bound, over the whole graph, in
Python (one read of `node` and the `contained_in` edges, then an `UPDATE` of the rows whose
level changed). A full derive of a 2,000-node graph is a few milliseconds, so every
`index_vault` pass — boot, reconcile, a verb's write, a move — runs it, and a re-mark or a
re-parent re-derives the subtree with no separate cascade. The changed uris are kept on the
store until the search index takes them (D4). `SCHEMA_VERSION` 20 → 21.

### D4. Search: the level on the chunk, kept by the index set

`search_chunks.sens` holds the owning entity's effective level (an inline item's own node
level, which is its owner's). The search store asks a level provider (the graph) when it
writes rows — `build` and `update_file` — and `IndexSet` hands it the graph's changed levels
after each graph pass (`restamp`), so a re-mark of a container moves every chunk under it
without rewriting a file. Graph runs before search in the index set, so a new entity's rows
are written with its level already derived. `SCHEMA_VERSION` 4 → 5.

### D5. `Visibility` is required

`Visibility(ceiling)` lives in `core/sensitivity.py`. It is a required keyword (no default) on
the graph's agent-facing reads — `nodes_named`, `nodes_prefixed`, `query_page`, `facet`,
`match_uris`, `link_ends`, `ancestors`, `child_counts`, `all_nodes`, `nodes_at_uris` — on the
search store's ranking reads — `lex`, `matches`, `lex_groups`, `vec`, `cosine_by_key`,
`best_by_key` — and on `Retrieval.page`/`search`, `entity_view`, `read_view`, `link_rows`,
`addressing.resolve`, the intro assemblers, the graph leg and the resources. The type checker
then names every call site, and each chooses: the indexer, validation and the CLI pass
`FULL`. Point lookups (`get_node`) and edge lists (`backlinks`, `outgoing`) stay unfiltered:
their nodes carry `sensitivity`, and each agent-facing caller joins through a filtered read.

### D6. Who gets which visibility

Built once per verb from the call's principal: `cli` → full; `mcp:*` and `ui` → normal,
raised by the opt-in; `job:*` → normal, never raised. A job driven in-process (`admin
run_job`) runs inside a `job:<name>` call, so it is not mistaken for the CLI.

### D7. Pre-filter before ranking; `withheld` counts private only

The exact text tier and the structural filter run at `max(ceiling, private)`, the rows above
the ceiling are dropped and, when the caller did not opt in, the private ones are counted as
`withheld`. Restricted rows are excluded in SQL and never counted: a count is an oracle
("1 withheld hit for BRCA1"). The related tier (BM25 and cosine pools capped at 200 chunks)
runs at the ceiling itself, so a sensitive chunk can never use up a slot of a normal answer.

### D8. Naming a withheld entity is refused, loudly

`read(ref)`, and `find` with `parent`, `backlinks_of` or `outgoing_of` naming a withheld
entity, refuse with `private_withheld` or `restricted` and a hint to retry with
`sensitive: {level, reason}` only if the user asked. A ref copied from a stub is not intent.

### D9. Stubs and masks

A link, a related row and an ancestor whose target is withheld is `{ref, sensitivity}` with
no title. In a read body, a `[[…]]` whose mention edge binds to a withheld target becomes
`[[type/id]]`: the anchor and the display text may both be the sensitive name. Inside a
withheld entity nothing is shown at all, so masking applies to visible entities only.

### D9a. A sensitive field is no filter

A field declared sensitive above the caller's level is refused as a `where` key, an `order` or
a `facet` (each would confirm or list its values), and left out of a row's `summary`. An item
of an inline-kind field declared sensitive is a node at least that level, so it is withheld
like an entity.

### D10. The opt-in

`sensitive: {level: private|restricted, reason}` on `find` and `read`. `private` raises the
ceiling and records `consent: agent`. `restricted` sends an elicitation (`approve`/`deny`,
the reason in the message); `approve` raises the ceiling with `consent: user`; `deny` or a
cancel is `consent_declined`; a client that did not declare the elicitation capability, or a
call with no MCP session, is `consent_unavailable`. Never "trust the flag".

Spike (in-process, fastmcp 3.4.4 `Client(elicitation_handler=…)`): a client with a handler
declares the capability and receives the prompt; one without leaves
`client_params.capabilities.elicitation` unset, which is checked before sending. Whether
Claude Code shows the prompt for a subagent's call and in auto mode is not testable here.

### D11. Lowering is guarded

Over MCP (any principal but `cli`) `update` refuses to lower or unset the entity's own mark,
and refuses a move whose new parent would lower its effective level below the old one unless
its own mark keeps it as high: `sensitivity_lower`. Raising is always allowed.

### D12. Audit v3

`Call` carries a mutable exposure record: the verb notes each sensitive ref it returned and
the consent it got; the audit emitter writes `exposed: [{ref, level}]` and `consent`. Empty
for normal calls (left out of the line).

## Risks / Trade-offs

- A restricted entity's **ref** is still shown in a stub; its id may carry a name. The
  owner renames those (migration); the doctor check is a follow-up.
- `get_node`/`backlinks`/`outgoing` carry no visibility: a new agent-facing reader built on
  them alone could leak. The canary contract test calls every tool and resource and catches it.
- Restricted is unreachable for a client without elicitation (headless `claude -p`): the
  CLI remains, and the menubar unlock is the documented fallback for a later change.
- A wikilink cut by a passage's window edge is not masked; a whole one is.
- Markdown no kind places, inside a sensitive container's folder, is indexed at normal. It is
  never a `find` row (only entities are), but it is in the keyword pool.
- `intro`'s asks section and an ask's `about` are not filtered (asks are the owner's own).
- A job's ceiling is normal for every job; a per-job ceiling from its manifest is not built.
