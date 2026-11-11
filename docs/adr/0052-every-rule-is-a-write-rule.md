---
id: 0052
title: Every rule is a write rule; the doctor runs the same rules for data that arrived without a write
statement: a2kay cannot write what breaks its rules: each is checked before data lands and refused with its fix; the doctor runs the same rules on data that arrived without a write.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0052 — Every rule is a write rule; the doctor runs the same rules for data that arrived without a write

## Context

The first real filing job (2026-10-17, ~460 tool calls, 268 writes in 21 minutes) got zero refusals and zero warnings,
and the doctor then found 11 link labels that named a target's kind, status or evidence (`|signal`, `|refused`, `|WBS`),
3 refused options with no body, and two call ids that were no instant (`2026-09-30_15-30-00Z.gmeet`). The rules existed:
`body_policy` was computed on every save and dropped because it was `warn`; the eight content checks ran only in the
doctor, which is CLI-only; a supplied id was never held to the kind's `id.type`. Every error-free write taught the agent
it was fine. The rule reached it as one abstract line ("a label names its target"), contradicted by the vault's own
"`|name` is display sugar", and `intro` cut that vault rule mid-sentence. `intro(kinds=[…], purpose="write")` returned `when_to_use` and the
fields only; the kind's guidance, body policy, conditions and id type were on `ontology.describe`, which agents cannot call.
And a link field naming an entity created later in the same job was refused (`link_not_found`) against the documented
behaviour. The validation review (2026-10-17) went through every check under the owner's principle (Q16): a2kay itself
must not be able to write anything that breaks its own rules.

## Decision

1. **Every rule is a write rule.** A rule is checked before data enters storage, and a refusal names the cause, the
   one field's spec and the fix — never the kind's whole schema (`details.kind` names the kind, `details.contract` is
   `intro(kinds=["…"])`). The content rules run inside `ValidationService.validate_entity` (`content_checks.entity_findings`),
   so a write and the doctor cannot disagree; the label rule reads the linked entities' names through a `NameIndex`:
   the store's at write time, the walked files in the doctor.
2. **The doctor is for data that arrived without a write** — a hand edit, a pull, a migration — and runs the same rules,
   plus the cross-entity ones a single write cannot see whole (`duplicate_alias` already in a vault, `duplicate_body`,
   `shadowed_name`). The sync gate holds pulled files to the same block rules.
3. **The table** (write-time severity; the doctor reports at the same severity):

   | block at write | warn, returned in the result | doctor-only |
   |---|---|---|
   | required_field (a missing title is this), relation_as_field, link_format, link_target, link_not_found, not_an_option, duplicate_member, undeclared_field, invalid_status, invalid_value, missing_section, wrong_type, plugin_not_installed, field_type_clash, frontmatter_parse, **body_policy**, **title_markup**, **path_link**, **link_label_mismatch** (labels the write adds), **known_key_in_extra**, **duplicate_entity** (same title, kind and parent, on create), **duplicate_alias** (an alias or handle the write adds that another entity under the parent answers to), **invalid_id** (new) | **broken_ref**/`unbound_link` (a link not created yet), **duplicate_body** (new; a long body another entity of the kind holds) | **shadowed_name** (aliases and handles only), type_coerce (a value a file already holds; a value a write sends is `wrong_type`), schema_drift, id_written_twice, unplaced_file, type_mismatch, schema_shape_mismatch (also refused at `ontology register`) |

   `title_missing` is gone: a kind that requires a title says so as `required_field`, at write and in the doctor.
4. **A kind declares when an expected body may stay empty**, on the condition that names the state:
   `conditions: [{when: {status: refused}, require: [refused_because, revisit_trigger], body: optional}]`. `body: optional`
   is the one thing a condition relaxes; the meta-schema refuses it on a kind that does not declare `body: expected`, and
   checks `body` itself (`expected | none | optional`). The kernel `option` declares it: a refused option says all it has
   in `refused_because`. The refusal says what the body holds (the guidance's body sections) and offers the exception.
5. **A link to an entity not created yet waits** (one rule, stated once): in a link field a name, or a `type/id` of a kind
   the field takes, is kept and binds when the entity appears; the write returns an `unbound_link` warning naming the
   nearest entities. `link_not_found` is a value that can never bind — no such kind, an id that is no id of its kind, a
   link inside a plain object (no edge) — and a body `[[link]]` that binds to nothing now (the vault holds no broken
   mention).
6. **An id fits its kind** (`invalid_id`): `number` is digits, `slug` lowercase words and hyphens, `date` `YYYY-MM-DD`,
   `instant` `YYYY-MM-DD_HH-MM-SSZ` in UTC, either with an optional `-<n>` that keeps two of one day apart; `given` is free.
   A call left without an id is named by `recorded_at`; a channel or a note goes in a field or an alias.
7. **Nothing is dropped.** Every warning a write earns comes back in `create`'s and `update`'s `warnings`
   (`check: reason`), the doctor-only ones excepted.
8. **`intro(kinds=[…], purpose="write")` is the kind's whole contract**: guidance, id rule, handle, placement, body policy with when it may
   stay empty, the conditions (`required_when` on each field, `rules` for the rest), unique fields, the attach shape and
   the vault's constitution sections scoped to its fields. `ontology.describe` reads the same helpers; a test pins that
   the two agree. Budget: 5,400 B per kind (was 5,120 B; ADR 0081). `intro` L0 drops whole paragraphs and rules, never half of one, and says how
   many it left out.

## Consequences

- An agent learns the rules from the first refusal, which names the fix, or before it from `intro(kinds=[…], purpose="write")`; the engine
  rules say the counter-example (`|signal`, `|refused`, `|WBS`) a one-line rule did not.
- A label already held when its target is renamed is not the next write's to answer for: only the labels a write adds
  are judged; `admin resync_link_names` mends stale ones and the doctor lists them.
- A vault holding data from before is held to the rules on its next write of that entity (a body, a title with markup,
  a value in `extra`), as it always was for required fields; the doctor lists all of it first. The owner's vault needs
  its `.a2kay/constitution.md` "`|name` is display sugar" line replaced by "a label is display only and still names the
  target" (Article 12), and the two `.gmeet` call ids renamed (the migration reports them through `invalid_id`).
- Ambiguity inside one scope can only arrive by hand: a write refuses a second title, alias or handle there.
- Rejected: keeping content checks doctor-only with warnings returned (teaches after the fact, and 98 % of writes are
  never warned); refusing every forward link (forbids how notes are written, and refused 4 of 15 creates in the job).

## History

- 2026-10-17: decided (owner, Q16: "a2kay itself must not be able to write anything that breaks its own rules"), from
  the validation review of the first real filing job. Turns the content checks of content-homes D3 from doctor-only
  warnings into write rules; narrows [[0050-identity-is-global-per-kind-handles-are-per-parent]]'s `shadowed_name` to
  aliases and handles and makes its `duplicate_alias` a refusal for what a write adds; amends
  [[0029-two-layer-validation-jsonschema-ratchet]] (`body_policy` and the content checks block at write and at the gate).
- 2026-10-23: amended by [[0072-the-warning-tier-retires-block-with-an-escape-or-a-counted-work-down]]: `shadowed_name` is no longer doctor-only; a write that adds a hiding alias or handle is refused unless the entity lists the name in `shadows`, and the doctor lists the old ones as info.
- 2026-11-11: the per-kind budget rose from 5,120 B to 5,400 B ([[0081-a-claim-is-an-assessment-under-a-research-a-quote-carries-its-language]]): an excerpt's `lang` and `translation` left the observation contract 3 B from the old ceiling, so an owner's own rule shed the kind's constitution.
