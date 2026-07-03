## Context

a2kay surfaces entities through typed verbs (`entity.read` etc.) reachable over MCP/HTTP/CLI. claude.ai is the de-facto UI for non-engineer instances (ADR 0022 names a future WebUI; until then the chat client *is* the UI). An MCP client distinguishes **tools** (the model decides to call) from **resources** (content the user/model attaches into context, listed and addressable by URI). a2kay has tools but no resources, so attaching an entity's content means a tool round-trip plus the model re-emitting the body.

`@app.mcp.resource(uri=...)` lands a FastMCP resource: a static URI returns fixed content; a templated URI (`kay://entity/{kind}/{id}`) becomes a resource *template* whose `{...}` segments bind to the handler's parameters. a2kit records the registration on `app.mcp` and installs it on the FastMCP server at serve time (`server.resource(uri, **kwargs)(wrapped)`); the surface is MCP-only by construction.

The vault already canonicalizes identity → path through `core.file_pattern` and reads markdown through `core.frontmatter_io`; `EntityRouter.read` composes exactly that. The `kay://entity/{kind}/{id}` URI scheme is the same one `EntityRouter._uri` already mints for graph nodes.

## Goals / Non-Goals

**Goals:**
- A `kay://entity/{kind}/{id}` resource that returns an entity's canonical markdown (frontmatter + body) as `text/markdown`, addressable by the same URI the graph already uses.
- A `kay://entity` index resource for discovery (what kinds exist, how many, how to address them) without enumerating every document.
- Identical content resolution to `entity.read` (one shared reader; the resource cannot drift from the verb).
- Clean not-found behavior for unknown kind/id.

**Non-Goals:**
- Exposing attachments / raw binaries as resources (entities only, per ADR 0015). Deferred.
- Enumerating all entities as individual static resources (templates are resolved on demand; a full per-entity listing at ~1.5k docs is push-heavy and unnecessary).
- Writing through resources (resources are read-only; mutation stays on `entity.update`).
- Advertising resources inside `intro` (MCP clients list resources natively; no discovery-handshake change).
- Per-entity access control (single-tenant per instance, unchanged).

## Decisions

**1. A templated resource `kay://entity/{kind}/{id}`, not N static resources.**
FastMCP resolves template segments to handler params on demand. One registration covers every entity; nothing is enumerated up front. Alternative (register one resource per node at boot) was rejected: O(vault) registrations, churn on every create/delete, and a huge resource list pushed to the client.

**2. Reuse one shared markdown reader; resource and verb cannot diverge.**
Extract the read core (`resolve path → frontmatter_io.read → serialize`) so both `EntityRouter.read` and the resource handler call it. The resource returns the **canonical on-disk markdown** (the same bytes git syncs), so what claude.ai attaches is exactly the file. Alternative (resource re-implements its own read) was rejected: two code paths, guaranteed drift.

**3. Register in `app_from_components`, closing over components.**
Resources are app-level FastMCP features, not Router verbs, but they need vault/ontology/graph. After the App is constructed, a `register_entity_resources(app, *, vault, ontology, graph)` helper attaches the two `@app.mcp.resource` handlers via closures. Keeps `app.py` the single composition root (consistent with how serve-services and config are wired there). Alternative (a Router) was rejected: a2kit Router verbs project to tools, not resources; `@app.mcp.resource` is the right primitive.

**4. The index lists kinds, not documents.**
`kay://entity` returns a compact markdown table: each kind, its count (from the ontology + graph), and the `kay://entity/<kind>/<id>` address shape. A client learns what is attachable and how to address it; it does not receive 1.5k URIs. Per-kind or full enumeration is a deferred follow-on if a client needs browse-by-list.

**5. Not-found raises; never crashes.**
Unknown kind (not in ontology) or missing id (no file) raises a typed error the MCP layer renders as a resource read failure. The handler does not fabricate empty content.

**6. Media type `text/markdown`.**
The content is markdown; declaring it lets clients render/attach correctly.

## Risks / Trade-offs

- **[Resource content can leak the whole entity, including frontmatter the agent would not normally surface]** → Same exposure as `entity.read`, same single-tenant trust boundary; resources are MCP-only and gated by the same auth as tools. No new principal gains access.
- **[`kay://entity` index could grow if a vault has very many kinds]** → Kinds are bounded by the ontology (tens, not thousands); listing kinds is cheap and stable. Documents are never enumerated.
- **[FastMCP template-param binding semantics differ from our verb kwargs]** → Covered by a registration test and a through-the-server read test; the handler signature mirrors the template segments exactly (`kind`, `id`).
- **[Resource read bypasses the audit `@audited` decorator used on verbs]** → Acceptable for v0.2: reads are already low-stakes and the activity log narrowed to read-side telemetry (ADR 0017); if needed, the shared reader can emit an activity record later. Noted as a follow-on, not a blocker.

## Migration Plan

Purely additive. Deploy registers two new resources; no data migration, no surface change to tools, no config. Rollback = remove the registration helper call. No client is required to use resources; tools keep working unchanged.

## Open Questions

- Should the index eventually support `kay://entity/{kind}` (list ids within a kind) as a middle tier? Deferred until a client needs browse-by-kind; the template + kinds-index cover attach-by-known-URI today.
- Should the shared reader emit a read-side activity record for resource reads (parity with `@audited` verbs)? Deferred; noted under Risks.
