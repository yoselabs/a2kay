---
id: 0082
title: The owner UI is derived from the ontology; the ontology only hints
statement: The owner UI is drawn from a model the server derives from the ontology; a kind's optional `ui:` block holds hints only (order, grouping, hiding, options, a queue), never look; no script names a kind.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-11-11
---

# 0082 — The owner UI is derived from the ontology; the ontology only hints

## Context

The first views of the owner UI (ADR 0078) name kinds in code: icons and colours per kind, the panels of a call, a
person, a project and a task, a triage queue of `action_item` and its fields. The ontology evolves, and the owner does
not want a UI edit for each change: a new kind should have a page, a renamed field should not break one, and a new plugin
(ADR 0042) should be browsable the day it is installed.

## Decision

1. **No UI script names a kind or a field.** What the UI knows about a kind comes from the ontology; a kind it has never
   seen is drawn with the same rules as every other. A test scans `ui/*.js` (the vendored library aside) for
   the names of the installed kinds, as it scans for HTML sinks.
2. **One read verb gives the UI the whole ontology.** `ontology_ui`, on the `api` surface and never on MCP, returns every
   kind as a consumer model: plugin, group, shape, parents, `time`, `summary`, each field (type, enum, status classes,
   the kind a link points to), the fields of other kinds that link to it, and its `ui` hints. The UI reads it once.
   - *Not `meta_intro`:* it is the agent's budgeted discovery card. It gives filters and link names but not what a link
     points to, nor shape, summary or status classes, and adding them would tax every agent read.
   - *Not `ontology_describe` per kind:* one call per kind, and the raw schema rather than what a page needs.
3. **The UI decides; the ontology hints.** From the model alone the UI derives:
   - a field's rendering by its type (a datetime reads "last month", a link is a link, an enum with status classes is a
     chip whose tone follows the class);
   - an entity's panels: the kinds that link to it through each link field (recent first, by their `time`), the
     entities it links to, what it contains when it is a container, and who links to it;
   - the calendar from `time`, a board from a status enum, a row's facts from `summary`;
   - a kind's colour and icon from its name and shape. **The ontology carries no look.**
4. **`ui:` hints, all optional, on a kind and on a field.** They say what structure cannot:
   - `order`: which fields and panels come first;
   - `together`: fields or panels that are shown as one block (`[started_at, ended_at, duration_sec]`);
   - `hide`: fields or panels that are noise on a page (`line_key`, `trust`);
   - `options`: the views a kind offers (group a board by `status`, order a list by `time`, a calendar on or off);
   - `queue`: `{status: <enum field>, waiting: <its class>}` or `{empty: <field>}` (waiting while that field is empty), with optional
     `owner: <field>` and `due: <field>`, makes the kind a source of Triage; any kind may have one, and Triage lists every declared
     queue (the empty-test form: ADR 0086);
   - on a field, `format`: a unit the type cannot say (`duration` for seconds).
   The UI may ignore a hint. A missing hint never breaks a page.
5. **Hints are checked like the rest of the ontology.** The meta-schema refuses an unknown `ui` key, a field a hint
   names that the kind lacks, and a `queue` whose fields or class do not exist. `EntityType` is the codec of the `ui`
   block, as it is of the rest of the file.
6. **Hints live in the kind's file, next to `summary` and `time`.** A plugin ships them with its kinds (ADR 0042).

## Rejected

- *Look in the ontology (icon, colour):* the owner does not want it there; the UI derives it.
- *The UI reads `meta_intro`:* too little, and agents would pay for what the UI needs.
- *Raw `find` arguments in a panel hint:* a query language inside yaml that every ontology change must keep valid.
- *Keeping the code tables:* each ontology change would stay a UI change.

## History
- 2026-11-11 — proposed after the owner asked that the UI follow the ontology as it evolves. The owner chose: no look in
  the ontology, hints only; a custom verb is acceptable; triage as a `queue` block, shown in several layouts to judge.
- 2026-11-11 — accepted by the owner, with the epic `a2kay-bfxg` filed; the first ticket is the `ontology_ui` verb.
- 2026-11-11 — the `queue` hint names the enum field (`status`) that carries the class, since classes belong to a field; and `options` is `{board, sort, calendar}` (a board's enum field, a list's order, a calendar on or off). Built in `a2kay-bfxg.2`.
- 2026-11-12 — a queue may wait while one field is empty, and `owner` is optional (ADR 0086, a2kay-ba8o.68): an ask is a queue.
- 2026-12-11 — `options.open` names the class of the board's enum field that is open, so a board opens on it and not on the first class on the wire (a2kay-lsdg.25). It needs a `board` and must be one of that field's classes; the meta-schema refuses it otherwise.
