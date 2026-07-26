## Why

a2kay's config is environment variables only — no file, no central loader; each call site
reads `os.environ` directly. The macOS LaunchAgent plist (app-generated) hardcodes a subset
of those vars, so adding a knob like `A2KAY_INBOX_DIR` means hand-editing a file that the
next `install` wipes. That trigger, and the requirement to run natively across macOS /
Linux / Windows / server, drove a four-track research loop (ADR 0035). The settled answer:
**the app self-resolves a typed config file (env vars as overrides), located per-OS via
`platformdirs`.** This change builds that layer — the foundation every native autostart
installer then consumes.

It also fixes a latent bug the research surfaced: a2kay dumps derived/rebuildable data and
logs under config-home, which `platformdirs` wants split into data/state/cache.

## What Changes

- Introduce a typed `Settings` schema (**pydantic-settings v2**) with precedence
  **defaults < `config.toml` < process env**. Every existing `A2KAY_*` name stays a valid
  env alias, so migration is non-breaking.
- Resolve paths via **`platformdirs`**, split by kind: config (`config.toml`, hand-editable),
  derived/rebuildable data, state/logs, runtime sockets — each in its native per-OS home.
  `A2KAY_CONFIG_HOME` remains the explicit override.
- **Deliberate behavior change:** the macOS config default moves `~/.config` →
  `~/Library/Application Support` (applied uniformly, never half-per-OS), with a one-time
  migration shim.
- **Secrets stay out of the file:** `A2KAY_TOKEN` / `A2KAY_SPOKE_*` are env / `secrets_dir`
  only; non-secret knobs move to `config.toml`.
- Add `a2kay config path` (print resolved location) and `a2kay config show --sources`
  (effective config + which layer each field came from) — mandatory diagnostics for a
  four-native-path + precedence-chain world.

Deliberately **out of scope** (separate changes per ADR 0035 sequencing): the per-OS
autostart installers (macOS refactor, Linux systemd, Windows Task Scheduler). This change
lands the config layer only — but it immediately lets the macOS plist stop hardcoding knobs,
because the app now self-resolves them.

## Impact

- New: a `config` module (`Settings` + `platformdirs` resolution) and `config` CLI verbs.
- Refactor: call sites reading `A2KAY_*` migrate to `settings.<field>` incrementally
  (env-first precedence keeps the old reads working during the window).
- New deps: `pydantic-settings`, `platformdirs`.
- New capability spec `config-resolution`.
- No MCP-surface change; no ontology/schema change.
