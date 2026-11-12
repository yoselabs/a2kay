---
id: 0086
title: An ask is a queue that waits while its answer is empty
statement: A ui.queue may wait while one field is empty (owner optional), so open asks show on Triage; ask gets an optional `on` datetime as its time.
concerns: [server, ontology]
status: accepted
decided_by: owner
updated: 2026-11-12
---

# 0086 — An ask is a queue that waits while its answer is empty

## Context

Questions from the system (the core kind `ask`) reached the owner only through MCP notices and `intro(view='asks')`; they never
appeared on the owner UI's Triage page or the calendar. The owner wants one place to see what waits on him, without filing
throwaway files for it. ADR 0082 item 4 made a queue need a status enum with classes and an owner field, which an ask has neither of:
it waits while it has no `answer`.

## Decision

1. **A queue says exactly one way of waiting** (amends ADR 0082 item 4): `status` with `waiting` (a class of that enum), or `empty: <field>`
   (the item waits while that field is empty). `owner` and `due` are optional. Nothing more: one equality or one empty-test on one
   field, never a condition list or an expression. ADR 0082 still refuses a query language in the ontology.
2. **The meta-schema checks it like the rest:** both ways at once, neither, `status` without `waiting`, and a field the queue names
   that the kind lacks are refused.
3. **The UI derives the empty-test, it does not ask the server for it.** `find` has no empty operator and gains none: the UI reads the
   kind's items and keeps those whose field is blank. No UI script names a kind.
4. **`ask` is a queue** `{empty: answer}` and declares `time: on`, an optional datetime the asker sets (a job copies the date of what
   the question is about), so Triage orders and ages the ask by it and the generic calendar places it on that day.
5. **No format change.** `on` is an optional field and a queue is an ontology hint; a vault written before them reads unchanged
   (nothing in `a2kay_migrations` reads either).

## Rejected

- *An `is_empty` operator in `find`:* a new part of the agent grammar for one UI need.
- *A second kind for UI items:* files that only mirror asks.

## History
- 2026-11-12 — accepted by the owner (a2kay-ba8o.65), amending ADR 0082.
