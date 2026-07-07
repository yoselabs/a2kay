## Why

a2kay's shipped ontology is Robin's K ontology: `research.yml` hard-codes
`Researches/{id}-{slug}/readme.md`, `id` is `required` on project/research/person
(the P###/R### scheme), and `scoping_doc` is pure consultancy flavor. A fresh vault
for anyone else inherits Robin's conventions. Before the K→a2kay migration pilot can
run, the shipped default must be **clean and universal** — "great straight away" with
no strings attached to K. The engine is already decoupled (kinds are pure vault data,
zero hardcoded names); only the *default content* and the *lack of an empty-start path*
leak K. This change closes that. Full rationale: `docs/design/k-migration-readiness.md`.

## What Changes

- Introduce **ontology packs** — a pack is a named, self-contained bundle of kind
  definitions + templates the installer can apply at init. The current single
  `install_bootstrap` becomes "install the `kernel` pack."
- Ship two packs: a neutral **`kernel`** (default) and a **`k`** pack (Robin's flavor).
  - `kernel`: `note`, `person`, `project`, `artifact`, `timeline`, `research`, `adr`.
  - `k`: `scoping_doc`, `company` (**new** kind — "necessary", K has it), and the
    K-specific overrides (P###/R### id scheme, `Researches/{id}-{slug}/readme.md`,
    `Projects/{id}-{slug}/README.md` folder conventions).
- **Clean-slate init**: a fresh vault can install **no pack** (zero kinds), so a power
  user builds ontology from scratch via `ontology.register` + an AI agent. Today
  `install_bootstrap` (`app.py:96`) unconditionally copies the full set.
- **Soften kernel ids**: `id` becomes **optional** on kernel `project`/`person`/
  `research` so `Projects/{slug}/` is legal for a fresh user. The required P### scheme
  lives only in the `k` pack (overriding the kernel kinds).
- **`profile` is no longer a shipped content kind.** Its identity-file / `intro`
  plumbing (ADR 0016) stays intact — the mechanism is unchanged; it is simply not a
  bootstrapped ontology kind a user browses or migrates. `Profile/me.md` + the
  `*.distilled.md` overlay behavior are unaffected.
- **`scoping_doc` leaves the kernel** into the `k` pack. `adr` **stays** in the kernel.
- Init grows a pack selector (which pack(s) to apply; default `kernel`, `none` for
  clean-slate, `k` layers Robin's flavor on top).

## Capabilities

### New Capabilities
- `ontology-packs`: the pack concept (on-disk shape of a pack, the shipped `kernel`
  and `k` packs, pack selection at init including clean-slate `none`, and layering a
  pack over the kernel). This is the mechanism that lets the shipped default be
  universal while Robin's flavor and future domain flavors travel as installable packs.

### Modified Capabilities
- `bootstrap-ontology`: the bootstrapped default is now the neutral `kernel` pack —
  `scoping_doc` and the P###/`profile` requirements are removed from it; `id` is
  optional on `project`/`person`/`research`; `profile` is dropped as a bootstrapped
  kind (plumbing retained elsewhere); `research`/`project` keep the composed `timeline`.

## Impact

- **Code**: `bootstrap/install.py` (pack-aware install; `BOOTSTRAP_TYPE_NAMES` becomes
  per-pack manifests), `bootstrap/ontology/` + `bootstrap/templates/` (reorganize into
  `packs/kernel/` + `packs/k/`; soften kernel ymls; add `company`), `app.py` (init pack
  selection + clean-slate; stop unconditional full install; profile-as-kind removal
  without touching the identity/`intro` path), `core/layout.py` (if a pack marker is
  recorded in `.a2kay/`).
- **Tests**: `bootstrap-ontology` scenarios that assert `Researches/{id}-.../readme.md`,
  required `id`, and `profile` as a bootstrapped kind move to the `k`-pack context or are
  re-pointed at the softened kernel; new pack-install + clean-slate tests; MCP surface
  invariant is unaffected (ontology verbs stay CLI-only, Gap 2 deferred).
- **Migration/back-compat**: `install_bootstrap` is idempotent and skips existing files,
  so Robin's already-bootstrapped vault is untouched; the `k` pack reproduces today's
  exact kinds for his vault. Existing archived changes referencing the old bootstrap set
  are historical and not rewritten.
- **Out of scope**: the migration manifest + deterministic writer (block 2), the pilot
  (block 3), and putting ontology verbs on the MCP surface (Gap 2).
