Tests-first (AGENTS.md §2): each implementation task is preceded by the test that fails
without it. `make check` green at the end of every numbered group. Scope = the config layer
only (ADR 0035 step 1); the per-OS autostart installers are separate later changes.

## 1. The typed Settings schema

- [ ] 1.1 Test: `Settings` resolves with precedence defaults < `config.toml` < env — a field
      set in all three yields the env value; set in file+defaults yields the file value.
- [ ] 1.2 Test: every current `A2KAY_*` name still works as an env alias, so a vault
      configured purely by env (today's behavior) is unchanged with no `config.toml` present.
- [ ] 1.3 Test: secrets (`A2KAY_TOKEN`, `A2KAY_SPOKE_*`) resolve from env / `secrets_dir` and
      are NOT read from `config.toml` even if present there.
- [ ] 1.4 Add the `Settings(BaseSettings)` schema with a `TomlConfigSettingsSource` and the
      customized source order.

## 2. platformdirs path resolution + the kind-split

- [ ] 2.1 Test: config / data / state / runtime dirs resolve to distinct locations, each
      suffixed by `<instance>`, and `A2KAY_CONFIG_HOME` overrides the config root.
- [ ] 2.2 Test: derived/rebuildable data no longer resolves under the config dir (the latent
      bug) — data_dir != config_dir.
- [ ] 2.3 Test: the macOS legacy-path migration shim — given a legacy `~/.config/a2kay/<i>/`
      and no new dir, startup adopts it; given `A2KAY_CONFIG_HOME`, the shim is bypassed.
- [ ] 2.4 Add the platformdirs-backed resolver with the kind-split and the migration shim.

## 3. Diagnostics

- [ ] 3.1 Test: `a2kay config path` prints the resolved config-file location for the active
      instance.
- [ ] 3.2 Test: `a2kay config show --sources` reports effective settings with each field's
      origin (default/file/env/secrets) and redacts secrets.
- [ ] 3.3 Add the `config path` and `config show` CLI verbs (CLI-only, off the MCP surface).

## 4. Incremental call-site migration (safe by env-first precedence)

- [ ] 4.1 Migrate the highest-value `os.environ.get("A2KAY_*")` reads to `settings.<field>`
      (start with `A2KAY_VAULT`, `A2KAY_INBOX_DIR`, `A2KAY_HISTORY_REMOTE`), leaving the rest for
      follow-up — env still wins, so partial migration is safe. Each migrated site keeps a
      test proving env override still applies.

## 5. Close out

- [ ] 5.1 Add `pydantic-settings` and `platformdirs` to deps.
- [ ] 5.2 Update `docs/backlog.md`: the seed-drift note is unaffected; record that the
      config layer landed and link the ADR 0035 autostart-installer sequence as the next
      changes.
- [ ] 5.3 `make check` green across the whole codebase, no carve-outs.
