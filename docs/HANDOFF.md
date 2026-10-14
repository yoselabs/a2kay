# Session handoff — resume here

Written 2026-08-02 at shutdown. High-signal state so the next session picks up cold.
Canonical parked work lives in beads (`bd ready`); this is just "where we are right now."

## The live thread — awaiting owner sign-off (blocks implementation)

**ADR 0035** (`docs/adr/0035-config-layer-and-native-autostart.md`) is **Proposed, not
accepted.** It settles a four-track research loop (macOS/Linux/Windows/prior-art; all
findings + source links preserved in `docs/research/0035-config-autostart.md`) into:

- Config = a typed `config.toml` the app self-resolves (env vars as overrides), via
  **pydantic-settings v2** + **platformdirs** (native per-OS paths, split by kind).
- Autostart = native single-layer per OS (LaunchAgent / systemd-user / Task Scheduler /
  Docker); each artifact is a static, config-free template. The app-level supervisor is
  removed (OS restart mechanism supervises); macOS menubar demotes to an optional sidecar.
- Secrets stay env / `secrets_dir`, never in the file.

**Two things the owner must confirm before any code:**
1. **The one contested decision — macOS config path.** ADR picks *native*
   (`~/.config` → `~/Library/Application Support` via platformdirs). 3 of 4 tracks agreed;
   the macOS track alone argued "keep `~/.config`, a2kay is a CLI tool." It's a visible
   behavior change (migration shim + `config path` mitigate). If the owner prefers
   `~/.config` everywhere, flip it before building.
2. **Sequencing.** Ships as a series, not one change. `typed-config-layer` (0/15 tasks) is the foundation and lands first — it immediately lets the macOS plist stop
   hardcoding knobs. Per-OS installers follow as separate changes (ADR 0035 "Sequencing").

**On sign-off:** build `typed-config-layer` first (tests-first; its spec and tasks were written under the former change flow and live in git history; restate them as an epic bead).

## Open changes

- `typed-config-layer` — 0/15, the config-layer foundation above. Ready to build on sign-off.
- `migrate-researches-projects` — 18/21. Code done (the `extract-shared-sources` job, dry-run
  by default). Remaining 3 tasks are **owner-only** (write to the real vault): run the job
  dry, review the 28 shared citations, re-run with `{"apply": true}`. Blocked on the daemon
  vault question below.

## Shipped this session (all on main, pushed, just check green each time)

- `inbox-adoption-receipt` — `origin_path` on the intro inbox line (the "what's safe to
  delete from the drop folder" receipt).
- `lean-stats-nonzero` — `stats` reports only non-empty kinds.
- `lean-l0-ontology` — lean L0 type menu; the intro manifest ceiling came *down* (6800→5500)
  for the first time after three raises.
- `source-vs-artifact-authoring-rule` — kernel constitution `## strength` rule.
- `reactive-verification` + `attachment-ingestion` (earlier) — full structured-ingestion arc.

## Operational items on the owner (none actionable by the agent — real vault is read-only)

1. **Which vault is real?** The daemon's `A2KAY_VAULT` points at `~/Workspaces/a2kay-vault`,
   NOT `~/Documents/Knowledge`. So the live daemon (drop folder, evidence matcher, bibliography
   extractor) never touches the K knowledge base. Several parked items resolve differently
   depending on the answer — this is the fork to settle first.
2. **Daemon restart is manual + deferred.** Until restarted, none of this session's changes are
   live in the running instance. `launchctl kickstart -k gui/$(id -u)/dev.a2kay.menubar`.
3. **`A2KAY_INBOX_DIR` unset.** Inbox inert until set. The hand-edit stopgap was blocked by the
   sandbox; the plist paste is in the conversation. **This is exactly what ADR 0035 makes
   unnecessary** — don't hand-edit; let the config layer land.
4. **Land the `## strength` constitution rule in the live vault** (seed is skip-if-exists;
   see bead a2kay-jx1o.1, seed drift).
5. **`philosophy.md`** rode into commit `5d40f75` (evidence feature). Decided: leave it —
   tracked and safe, only cosmetic. No action unless the owner wants it split.

## Standing constraints (do not drift)

Read-only real vault · no metered Anthropic API ($20/run — subscription/cheap only) · no PRs
for solo repos (merge to main + push) · **do not spawn Fable — exhausted** · tests-first ·
`just check` green with no carve-outs · commit messages end with the Co-Authored-By line.
