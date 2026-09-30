## Why

Once `strict-kind-fields` refuses undeclared keys, every key kay-vault carries has to be declared,
moved into `extra`, or dropped. An investigation of all 84 (kind, key) pairs (2026-09-30) and the
owner's decisions sort them:

- **drop**: `timeline.of` (232, always empty), `research.opened` (empty or the migration date),
  `project.kind`/`name` (duplicate `type`/`title`), `decision.source_id` (K-local numbers), `tags`
  words that name nothing (770 uses);
- **move**: `source.link` → `url`; `company.body` → the body; `register_item.source_id` (`P001`) →
  `aliases`, so the handle resolves as a link;
- **extra**: migration provenance (`k_source`, `migration_status`, `sources_note`) and the 91
  health/register rows (a health pack is its own later change);
- **declare**: real relations the ontology cannot say today.

## What Changes

Kernel and k packs:

- `project`: `origin: link[company|person]` (who brought it; empty means the owner's own),
  `client: link[company]` (who it is for, when that differs), `research: list[link[research]]`.
  `relationship` is dropped: personal is "no origin".
- `stage`: `research: list[link[research]]`. A research sees where it was used through backlinks.
- `person`: `employment: list[employment]`, a new inline kind with `company: link[company]`
  (required), `role`, `since`, `until`; an item with no `until` is current.
- `decision`: `statements: list[statement]`, so its 139 statements are indexed.

Data (kay-vault, through a2kay's store, driven by the doctor): the drop/move/extra rows above;
tags that name an entity become fields (43 person tags → `employment`, 10 research tags →
`project.research`, the rest dropped); `client`/`relationship` become `client`/`origin`;
`research.related` becomes body links.

## Capabilities

### Modified Capabilities

- `bootstrap-ontology`: the fields above.

## Impact

Depends on `strict-kind-fields` (union links, `extra`). After it, `a2kay doctor` on kay-vault
reports no `undeclared_field`.
