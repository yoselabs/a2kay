## 1. Pack layout on disk

- [x] 1.1 Create `bootstrap/packs/kernel/` with `pack.yml` (`kinds: [note, person, project, artifact, timeline, research, adr]`) and move the neutral ontology ymls + templates into it.
- [x] 1.2 Soften the kernel ymls: `id` optional on `project`/`person`/`research`; drop the `{id}-` prefix from patterns (`Projects/{slug}/README.md`, `Researches/{slug}/README.md`, `People/{slug}.md`); remove `scoping_doc` from `project`/`research` `allowed_relations`; remove the bootstrapped `profile` relation from `person`.
- [x] 1.3 Create `bootstrap/packs/k/` with `pack.yml` (`extends: kernel`, `kinds` adds `scoping_doc`, `company`) and the K-flavored override ymls: `research.yml` (`Researches/{id}-{slug}/readme.md`, required id, scoping_doc relation), `project.yml` (`Projects/{id}-{slug}/README.md`, required id, scoping_doc relation), `person.yml` (`{id}-{slug}`, profile relation), `scoping_doc.yml`, and the **new** `company.yml` + `templates/company.md`.

## 2. Pack-aware installer

- [x] 2.1 Write `tests/bootstrap/test_pack_install.py` first: installing `kernel` yields exactly the kernel kinds (no scoping_doc/company); installing `k` resolves `extends` and layers so `research.yml` is the K override and `company.yml`/`scoping_doc.yml` are added; installing `none` yields an empty `.a2kay/ontology/`; a pre-existing hand-edited kind file is skipped without `force`; the `.a2kay/pack.yml` marker records the installed pack.
- [x] 2.2 Refactor `bootstrap/install.py`: replace the fixed `BOOTSTRAP_TYPE_NAMES` with `install_bootstrap(layout, *, pack="kernel", force=False)` that loads `packs/<pack>/pack.yml`, resolves `extends` transitively (bases first), copies ontology+templates+jobs with the existing skip-if-exists idempotency, short-circuits on `pack="none"`, and writes the `.a2kay/pack.yml` marker.
- [x] 2.3 Add a `pack_marker` path to `core/layout.py` (`.a2kay/pack.yml`).

## 3. Init pack selection

- [x] 3.1 Wire pack selection into `app.py` init: default `kernel`, accept a selection (CLI flag `--pack` with env fallback), pass it to `install_bootstrap`; stop the unconditional full-set install.
- [x] 3.2 Test: default init installs kernel only; `--pack k` installs the layered K set; `--pack none` installs zero kinds and the vault still boots (services init against an empty ontology).

## 4. Profile → identity (audit DONE — already path-based, D6)

- [x] 4.1 Audited every `profile` read (`admin.profile_get/set`, `discovery.py`, `profile_suggestion`, MetaRouter): identity is already path-based (`Profile/me.md` via `frontmatter_io`; backlink URI needs no registered kind). No severing needed.
- [x] 4.2 Add `Profile/me.md` to the `admin.reconcile` skip/allowlist so its `type: profile` frontmatter (kind no longer registered) is not flagged as unknown-type (warning-class; same class as `*.distilled.md`).
- [x] 4.3 Test: `intro` works on a `kernel`-only vault with a hand-written `Profile/me.md` (no `profile` kind registered); `distilled-overlay` indexer-skip still holds independently.

## 5. Spec reconciliation

- [x] 5.1 Re-point `bootstrap-ontology` spec: the universal scenarios describe the softened kernel; the K-specific behavior (P###, `readme.md`, `scoping_doc`, singleton `profile`) is asserted in the `k`-pack context / `ontology-packs` spec.
- [x] 5.2 Add/confirm the `ontology-packs` spec scenarios have tests (kernel install, k-over-kernel layering, clean-slate `none`, marker).
- [x] 5.3 `openspec validate ontology-kernel-and-packs --strict` is green.

## 6. Definition of Done

- [x] 6.1 Robin's existing vault is untouched by any check (idempotent skip verified); a fresh `--pack k` vault reproduces today's exact kind set.
- [x] 6.2 Run `make check` (ruff + ruff format + ty + a2lint + pytest) green over all of `src/` and `tests/`.
