## Context

The engine is already ontology-agnostic (kinds are vault data under
`.a2kay/ontology/`, zero hardcoded names). The leak is entirely in the *bootstrap seed*:
`install_bootstrap` (`app.py:96`) unconditionally copies a fixed `BOOTSTRAP_TYPE_NAMES`
tuple whose ymls encode K conventions (P### ids, `Researches/{id}-.../readme.md`,
`scoping_doc`). This change reshapes the seed into selectable **packs** without touching
the engine. Grounding + block sequencing: `docs/design/k-migration-readiness.md`.

## Goals / Non-Goals

**Goals:**
- A neutral `kernel` pack that a fresh vault gets by default — universal, soft ids.
- A `k` pack that reproduces Robin's exact current kinds (so his vault is unchanged and
  the migration pilot has its flavor).
- A clean-slate init (`none`) that installs zero kinds.
- Pack layering: `k` extends `kernel`, overriding some kinds and adding others.
- No engine changes; ontology verbs stay CLI-only (Gap 2 deferred).

**Non-Goals:**
- The migration manifest/writer (block 2) and the pilot (block 3).
- A pack registry / remote pack fetching — packs ship in-package for now.
- Putting `ontology.register` on the MCP surface.

## Decisions

### D1. A pack is a package directory with a manifest
`bootstrap/packs/<name>/` containing `pack.yml` (name, description, optional
`extends: <base>`, ordered `kinds:` list), `ontology/*.yml`, `templates/*.md`, and
optional `jobs/`. `install_bootstrap` takes a pack name, resolves `extends` transitively,
and applies bases first then the pack on top. *Alternative rejected:* a single
flat manifest file — loses the one-file-per-kind editability the vault already relies on.

### D2. Layering = same-named kind overwrites; new names add
Applying `k` over `kernel` copies kernel's ymls, then `k`'s ymls; a `k` `research.yml`
(with P### + `readme.md`) **replaces** the kernel `research.yml`, and `scoping_doc.yml`/
`company.yml` are **added**. Copy order encodes precedence; the installer's existing
skip-if-exists idempotency is preserved (last writer within a single install wins, but a
pre-existing user file is never clobbered without `force`). *Alternative rejected:*
deep-merge of yml fields — too clever, hard to reason about; whole-file override is
predictable and matches how a user would hand-edit.

### D3. Clean-slate = `none` installs nothing
Init accepts a pack selection: default `kernel`, `k` (implies kernel via `extends`),
or `none`. `none` scaffolds `.a2kay/ontology/` empty; the vault is fully functional and
the user builds kinds via `ontology.register`. `app.py` stops calling the unconditional
installer and calls the pack-aware one with the selected pack (env/flag; default
`kernel`).

### D4. Record installed pack in `.a2kay/`
Write a small `.a2kay/pack.yml` marker (`{installed: [kernel], version: ...}`) so re-init
is idempotent, `force` refreshes the right pack, and a later `update` knows the baseline.
The marker is descriptive, not a lock — the vault ontology files stay authoritative.

### D5. Soften kernel ids in the kernel ymls only
Kernel `project`/`person`/`research`: `id` field `required: false`; file patterns lose
the `{id}-` prefix (`Projects/{slug}/README.md`, `Researches/{slug}/readme.md`,
`People/{slug}/README.md` — or keep `People/{slug}.md`). The `k` pack's copies restore
`required: true` + the `{id}-` patterns. Kernel `research`/`project` keep the composed
card-1 `timeline`; `adr` stays in kernel; `scoping_doc` exists only in `k`.

### D6. `profile` leaves the bootstrapped ontology; identity plumbing is ALREADY path-based
`profile` is dropped from the kernel and NOT auto-shipped. **Audit finding (2026-07-07):
the identity plumbing is already fully path-based — no severing needed.** Verified:
`admin.profile_get`/`profile_set` (`admin.py:311-324`) touch `Profile/me.md` directly via
`frontmatter_io` (no `entity.create`, no schema lookup, no ontology validation);
`discovery.py:95-97` reads `me.md`/`me.distilled.md` by path; `profile_suggestion` uses
`kay_uri.build("profile","me")` only as a backlink-target URI string, which resolves
regardless of whether a `profile` kind is registered. So the "path-based target" is the
existing reality, not a refactor.

The one residual: `Profile/me.md` carries `type: profile` frontmatter for a kind that is
no longer registered, so `admin.reconcile` may flag it as an unknown type (warning-class,
not a break — same class the `*.distilled.md` skip already handles). Task 4 therefore
shrinks to: add `Profile/me.md` to the reconcile skip/allowlist and add a `kernel`-only
`intro` test. The `k`-pack `profile` fallback is retained but is **not expected to be
needed**.

## Risks / Trade-offs

- **[Dropping `profile` breaks agent bootstrap/`intro`.]** → D6: make identity path-based
  and add a `kernel`-only `intro` test; fallback is `profile` in the `k` pack. This is the
  single highest-risk item — verify before touching the profile kind.
- **[`bootstrap-ontology` spec scenarios assert K conventions]** (readme.md casing,
  required id, profile singleton). → Re-point those scenarios: universal ones move to the
  softened `kernel`, K-specific ones (P###, readme.md, profile singleton) move to a
  `k`-pack spec context. The behavior still exists — just in the `k` pack.
- **[Layering precedence confusion]** if a user later hand-edits a kernel kind then
  installs `k`. → Skip-if-exists protects the user file; `force` is the explicit refresh.
  Document that `k` is meant for a fresh vault or an explicit layered install.
- **[Pack proliferation]** (everyone wants a pack). → Out of scope; only `kernel` + `k`
  ship. The mechanism generalizes but no registry is built now.

## Migration Plan

1. Reorganize `bootstrap/ontology|templates` into `bootstrap/packs/{kernel,k}/` with
   `pack.yml` manifests; `k` `extends: kernel`.
2. Make `install_bootstrap(pack=...)` pack-aware + resolve `extends`; add `none` short
   circuit; write the `.a2kay/pack.yml` marker.
3. `app.py`: select pack at init (default `kernel`), stop unconditional full install.
4. Sever profile→identity coupling (D6) or place `profile` in `k`; add the `kernel`-only
   `intro` test.
5. Re-point `bootstrap-ontology` spec scenarios; add `ontology-packs` spec + tests
   (kernel install, k-over-kernel layering, clean-slate `none`, marker).
6. Robin's existing vault: no action (idempotent skip); to adopt the `k` pack cleanly he
   re-inits a fresh vault with `--pack k` for the pilot, leaving current K untouched.

**Rollback:** revert the change; `install_bootstrap` returns to the fixed tuple. Vaults
created with a pack keep their `.a2kay/ontology/` files (authoritative) regardless.

## Open Questions

- Kernel `person` pattern: keep `People/{slug}.md` (leaf) or move to
  `People/{slug}/README.md` (container) for parity with project/research? (Leaning: keep
  leaf — simpler default; `k` can make it a container.)
- Is `adr` neutral enough for the kernel, or should it also be `k`-pack? (User leans
  kernel; revisit if a non-dev tester finds it noisy.)
- Pack selection surface: env var vs an `a2kay init --pack` flag vs both. (Leaning: a CLI
  flag with an env fallback, default `kernel`.)
