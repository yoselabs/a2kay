## Context

`source.yml` already declares a field named `origin` (free-text string describing where a citation comes from, e.g. "web"/"paper"/"interview"). The proposal's `origin` link field on `STATEMENTS_FIELD` would collide in name (different type, different meaning: a link to a person/company/call, not free text) — renamed below to `attributed_to` to avoid confusion between "what kind of citation is this" (`source.origin`, string) and "who/what said this claim" (`STATEMENTS_FIELD.attributed_to`, link).

Pack inheritance (`src/a2kay/bootstrap/install.py`): `pack_kinds()` unions each pack's `kinds:` list along the `extends` chain; a same-named ontology file in a derived pack **fully replaces** the base pack's file (not a merge/diff). Confirmed by diffing `kernel/ontology/source.yml` vs `k/ontology/source.yml` — only `file_pattern` and `id`'s `required` differ, but the k file restates every field. This matters because `research.yml`/`project.yml` are both overridden in full by the `k` pack (for its `{id}-{slug}` numbering convention) — adding `signal`/`purchase_list` to `allowed_relations` in the kernel files alone will NOT propagate to vaults running the `k` pack. Both copies must be edited.

## Goals / Non-Goals

**Goals:**
- Add `signal` and `purchase_list` as kernel kinds, nested under `research`/`project`.
- Add `attributed_to` to the single canonical `STATEMENTS_FIELD`.
- Keep both kernel and k pack ontology files in sync for the relation additions.

**Non-Goals:**
- No migration of actual K content.
- No `hypothesis` kind (deferred — see proposal).
- No bespoke `items:` schema for `purchase_list` — line items are `statements`.
- No change to `source.origin`'s existing meaning/type.

## Decisions

- **`origin` → `attributed_to`**: renamed to avoid the `source.origin` name collision described above. `type: string` link (same convention as `STATEMENTS_FIELD.link`), optional, not restricted to a specific target kind at the schema level (person/company/call are all valid targets; referential validation is lazy per the existing pending-edge design, so an early link to a not-yet-created `call` kind — which doesn't exist yet either — will simply resolve later or stay pending, consistent with how every other cross-kind link already behaves).
- **`signal` file_pattern**: `{parent_path}/signals/{slug}.md` — slug only, no `{n}`/`{id}` ordinal. Alternatives considered: zero-padded ordinal like `decision` (`{n:04}`) — rejected, this is exactly the pattern the user flagged as an artificial ceiling given expected signal volume; unpadded ordinal like `research`/`project` (`{id}`) — rejected too, an ordinal number carries no information for a raw observation the way it does for a numbered decision-in-sequence; a slug (derived from the observation's own short title) is more legible in a growing `signals/` folder anyway.
- **`purchase_list` file_pattern**: `{parent_path}/purchase-lists/{slug}.md` — same reasoning, plus multiple purchase lists can coexist under one research/project (e.g. separate trips), so a slug (not a singleton) is required.
- **Both new kinds are kernel-only** — no `k`-pack ontology override file needed for `signal.yml`/`purchase_list.yml` themselves, since `{parent_path}` resolves correctly regardless of which pack's `research.yml`/`project.yml` is active. Only the `allowed_relations` additions need duplicating into `k`'s copies of `research.yml`/`project.yml`.
- **`signal` declares no `default_strength`** (correcting the original proposal, which said `default_strength: asserted`): `core/basis.py` defines `asserted` as the system's *derived* floor when no evidence exists at all, not an authored tier — the meta-schema's `default_strength` enum only accepts `corroborated`/`documented` for exactly this reason (`ontology_engine`/meta-schema rejected `asserted` as an invalid enum value during implementation, confirming the design intent). A signal with no evidence already floors at `asserted` automatically; declaring it would be redundant, and was schema-invalid regardless. (`artifact`/`source` DO declare `default_strength` because they represent already-vetted deliverables/citations that start one or two rungs above the floor — a signal starts at the floor itself, which needs no declaration.)
- **`purchase_list` gets no `default_strength`**: it isn't itself evidence for anything, so the field doesn't apply (matches `research`/`project`/`decision`, which also have none).
- **Both new kinds declare `aliases`/`legal_name`**: every kernel kind carries these two identity fields (`test_kernel_kinds_declare_identity_conventions` enforces this); the original proposal's field lists omitted `legal_name` for both and `aliases` for `purchase_list` — added during implementation once the test caught the gap.

## Risks / Trade-offs

- [Risk] `attributed_to` links to kinds (`call`) that don't exist yet in either pack → pending-edge mechanism already handles this cleanly (confirmed working end-to-end for Companies/People forward-refs); no mitigation needed beyond what's shipped.
- [Risk] Editing both kernel and k copies of `research.yml`/`project.yml` is easy to do inconsistently → mitigated by doing both edits in the same task and diffing before/after (same check used for the `source.yml` kernel/k comparison above).
- [Trade-off] Not giving `purchase_list` a structured `items:` field means list items sacrifice some type safety (e.g. no dedicated `price`/`vendor` sub-fields) in exchange for reusing existing, already-validated machinery and staying adjustable while the real shape is still unknown.

## Open Questions

None outstanding — all points raised during discovery (folder placement, id ceiling, origin-vs-evidence, hypothesis deferral) were resolved in conversation before this change was proposed.
