---
id: 0089
title: An entity's web link is a pattern the server states once, from its own address
statement: The connect-time instructions tell an agent to name each entity as `[type/id](<base>/e/type/id)`, the base fixed at startup; `/e/<kind>/<id>` redirects to the web UI.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-11-19
---

# 0089 — An entity's web link is a pattern the server states once, from its own address

## Context

An agent says "saved as doc/q3-notes" and the ref is not clickable. The owner wants a click to show the entity in the
web UI (ADR 0078). The server runs on the owner's Mac, on Sol, or in a container behind a reverse proxy, and one vault
may be served by two instances (ADR 0040): no single address is right for every caller, and an address in the
git-synced vault config would give one instance's address to the other.

## Decision

1. **A web link is `<base>/e/<kind>/<id>`.** The name is "web link" (CONTEXT.md already uses *link* for a link field's
   value). `GET /e/<kind>/<id>` answers 307 to `/ui/e/<kind>/<id>` (history routing, ADR 0098), under the proxy's prefix. An id outside
   `[A-Za-z0-9._-]` is 404, never a redirect, so a link needs no escaping (the write path already refuses such an id).
2. **The base is one address per server, fixed at startup**: `A2KAY_WEB_URL` if set (the public address behind the operator's
   reverse proxy), else the address the server listens on (`http://127.0.0.1:<port>`; a wildcard bind becomes loopback).
   It is an environment variable, never in `.a2kay/config.yml`. With no HTTP server (stdio) there is no base: nothing
   serves the web UI there. `X-Forwarded-Prefix` still chooses the path prefix the page and the redirect are mounted under.
3. **The pattern is in the connect-time instructions, once**: the pitch adds "Name an entity in a reply as
   `[type/id](<base>/e/type/id)`" (about 30 tokens, once per session). No write result, `intro` or TSV (ADR 0085) carries a
   link: it costs nothing per write, whether one entity or fifty, and it covers an entity a `read` or `find` returns too.
   `A2KAY_MCP_INSTRUCTIONS` (ADR 0022) still replaces the whole pitch.
4. **The guard lets a cross-site click through to two places only**: a top-level `GET`/`HEAD` with
   `Sec-Fetch-Mode: navigate` to `/e/...` or to the page (`/`, `/ui`, `/ui/`). A link clicked in claude.ai on the web or a
   phone is such a navigation; it reads nothing across sites. `/api/`, `/mcp`, `/healthz`, the page's own files, any
   other method or mode, and the Host and Origin rules stay as they were.

## Consequences

- An owner on the same machine gets `http://127.0.0.1:<port>` with nothing to set; behind Traefik the operator sets
  `A2KAY_WEB_URL` once. Two instances of one vault each state their own address.
- A caller reaching the server by another route than the one the base names (an SSH tunnel on another port, a second
  proxy) gets a link that does not open. The per-request base of the first shape did handle this; it is gone, because
  FastMCP cannot send per-request instructions (checked on 3.4.8) and the per-write fields it needed cost tokens.
- Whether an agent follows the instruction is not testable here (no real model in a test, ADR 0067). Three isolated Sonnet
  runs given the instruction and write results with no link made 9 of 9 correct links. The manual check after a release
  stays: ten single creates and one batch in a fresh session, at least four of five cited entities with a correct link.

## Rejected

- **The template once per call (the second shape, a2kay-x7av).** About 25 tokens for the call, but an agent fills in `{ref}`
  for the first entity and leaves the rest bare: 5 of 9 correct links in three isolated Sonnet runs of one doc, one project and
  one person, against 9 of 9 for a finished `link` per entity. The finished link costs about 25 tokens per entity, 1,250 for a
  batch of fifty: the price of a link that works.
- **A bare `url` per entity.** 0 of 9 in the same probe: agents wrote the raw address or dropped the kind from the label.
- **A `link` on each written entity (the third shape, a2kay-x7av).** 9 of 9 in the probe, but about 25 tokens per entity,
  1,250 for a batch of fifty, and nothing for an entity a `read` or `find` returns. The instruction does as well for none.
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
- 2026-11-19 — decisions 2-4 rewritten (a2kay-x7av): the per-request base, the template on a write and the `intro` sentence are replaced by one startup base and one sentence in the connect-time instructions, after a probe showed it works as well and costs nothing per write.
