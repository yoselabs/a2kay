# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
The owner, one person, on localhost today; later behind an oauth2 proxy, and then other people (scope of that audience undecided). The job: browse and review a personal knowledge base that holds typed entities (people, projects, docs, conversations, tasks and more), find things, follow links, judge what needs attention (triage), and see the shape of the vault (graph, kind map, calendar). Agents read the same vault through MCP; the UI is the human's window onto it.

## Product Purpose
a2kay's web UI is a read-only owner surface over the same verbs agents use (ADR 0103). It replaces Obsidian for browsing and reviewing. Editing entities, not files, through a form built from the ontology comes later. Success: the owner finds and reads any entity quickly, understands its relations, and spots what needs review, without opening a file.

## Positioning
The UI is derived from the ontology (ADR 0082): kinds, fields and widgets come from the vault's own type definitions, never hard-coded kind names. No other notes app can show a typed, agent-maintained vault this way.

## Operating Context
Local web page served by the a2kay daemon on port 7842 (tray menu opens it). Views: home/dashboard, entity page with breadcrumbs, relation panels and rendered markdown body, sidebar tree over `contained_in`, search, graph, kind map, calendar, triage. Every view calls `POST /api/<verb>`. Vaults hold thousands of entities; some bodies are very large.

## Capabilities and Constraints
- Read-only now; editing later via form, Markdown-native body, no Obsidian.
- No JS build step: vanilla ES modules, vendored markdown-it, Tailwind compiled to CSS.
- No kind names hard-coded in JS; the UI follows the ontology.
- Must also be usable as MCP Apps (`ui://`) later; undecided, depends on a Claude Desktop probe never run.
- Dark mode is required; light and dark both ship.
- Fixtures and examples use fictional data only (Acme, Fabrikam, Robin Vale).

## Brand Commitments
Name: a2kay. No logo or voice guide exists. No binding fonts or colours: the owner chose to redesign the visual world.

## Evidence on Hand
Hands-on review with screenshots: `docs/design/web-ui/review-2026-11-12/` (26 defects, contrast near 2.5:1 on sidebar labels, mobile sidebar stacks above content, wikilinks shown raw, tab title always "A2K"). Detector run: Inter, 18 gray-on-colour, indigo AI-palette tells. No testimonials, customers or benchmarks exist; none may be invented.

## Product Principles
- One render path: the same data and shapes for every surface.
- Scan first: the owner skims to decide; hierarchy beats decoration.
- The ontology drives the interface; the design never names a kind.
- Honest states: truncated, missing, unresolved and empty are shown, never silent.

## Accessibility & Inclusion
Other people may use it later, so target WCAG AA contrast, keyboard operation (Cmd-K, `/`, Esc) and a usable phone layout.
