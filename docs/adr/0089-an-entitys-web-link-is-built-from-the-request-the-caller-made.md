---
id: 0089
title: An entity's web link is built from the request the caller made
statement: Each entity a write names carries a finished markdown link `[type/id](<base>/e/type/id)` built from the request; `intro` states the template; `/e/<kind>/<id>` redirects to the web UI.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-11-17
---

# 0089 — An entity's web link is built from the request the caller made

## Context

An agent says "saved as doc/q3-notes" and the ref is not clickable. The owner wants a click to show the entity in the
web UI (ADR 0078). The server runs on the owner's Mac, on Sol, or in a container behind a reverse proxy, and one vault
may be served by two instances (ADR 0040): no single address is right for every caller, and an address in the
git-synced vault config would give one instance's address to the other.

## Decision

1. **A web link is `<base>/e/<kind>/<id>`.** The name is "web link" (CONTEXT.md already uses *link* for a link field's
   value). `GET /e/<kind>/<id>` answers 307 to `/ui/#/e/<kind>/<id>`, under the proxy's prefix. An id outside
   `[A-Za-z0-9._-]` is 404, never a redirect, so a link needs no escaping (the write path already refuses such an id).
2. **The base is derived from the request**: the scheme from `X-Forwarded-Proto` (else `http`), `Host`, and the path
   prefix from `X-Forwarded-Prefix`. `Host` has already passed the guard's allow-list (421 otherwise, ADR 0078 item 7),
   so a spoofed name is refused before it can reach a link; the two forwarded headers choose only the scheme and the
   prefix, and a value outside a small shape is ignored. No setting is needed behind the operator's own proxy.
3. **`A2KAY_WEB_URL` overrides the derivation** for a proxy that rewrites the headers. It is an environment variable, never
   in `.a2kay/config.yml`. With no HTTP request (stdio, a job, the CLI) there is no base, even when it is set: nothing
   serves the web UI there.
4. **A write hands over a finished link for each entity it names; `intro` states the template.** `create` and `update` (single
   or batch) return `link`: `[doc/q3-notes](<base>/e/doc/q3-notes)`, on each written entity's own result (never on a batch's
   call, a refusal or a delete). An agent copies it. `intro`'s overview `next` states the template `[ref](<base>/e/{ref})` in
   a sentence, for the entities a `read` or `find` returns, which carry nothing. Both only when a base exists. The TSV
   (ADR 0085) carries nothing.
5. **The guard lets a cross-site click through to two places only**: a top-level `GET`/`HEAD` with
   `Sec-Fetch-Mode: navigate` to `/e/...` or to the page (`/`, `/ui`, `/ui/`). A link clicked in claude.ai on the web or a
   phone is such a navigation; it reads nothing across sites. `/api/`, `/mcp`, `/healthz`, the page's own files, any
   other method or mode, and the Host and Origin rules stay as they were.

## Consequences

- A caller on loopback gets `http://localhost:<port>`; one behind Traefik gets the public address. Two callers of one
  server get different bases, which is right.
- The connect-time instructions cannot carry the template: FastMCP's `on_initialize` hook sees the headers but a change it
  makes to the result's instructions is not sent (checked on 3.4.8). `intro` is the one place.
- Whether an agent copies the link correctly is not testable here (no real model in a test, ADR 0067). The shape was chosen
  by an isolated probe (see Rejected); the manual check after a release stays: ten single creates and one batch in a fresh
  session, at least four of five cited entities with a correct web link.

## Rejected

- **The template once per call (the second shape, a2kay-x7av).** About 25 tokens for the call, but an agent fills in `{ref}`
  for the first entity and leaves the rest bare: 5 of 9 correct links in three isolated Sonnet runs of one doc, one project and
  one person, against 9 of 9 for a finished `link` per entity. The finished link costs about 25 tokens per entity, 1,250 for a
  batch of fifty: the price of a link that works.
- **A bare `url` per entity.** 0 of 9 in the same probe: agents wrote the raw address or dropped the kind from the label.
- **`intro` as the only place.** Tried first (PR 97) and refuted by the manual check: an agent creates entities without calling `intro`.
- **A `url` setting in the vault config.** The file is synced between instances.
- **An inline card as the default.** A host draws a card for every call of a tool that declares one; whether frames
  stack is untested. The card is a separate, later `show` tool.
- **`/{kind}/{id}` with no `/e/`.** About two tokens saved, at the price of the top-level names (`ui`, `api`, `mcp`,
  `healthz`) that a user-extensible kind could collide with.

## History
- 2026-11-17 — accepted from the owner's grill on a2kay-es7d.
- 2026-11-17 — decision 4 amended (a2kay-x7av): the manual check of PR 97 found an agent created 14 entities with no link, because it never called `intro` first. The template now rides on each write result.
- 2026-11-18 — decision 4 amended again (a2kay-x7av): the template once per call was filled in for the first entity only; each written entity now carries a finished `link`.
