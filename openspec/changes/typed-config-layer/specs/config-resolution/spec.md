## ADDED Requirements

### Requirement: Configuration resolves from a typed layered source

a2kay SHALL resolve its configuration from a single typed schema with precedence
**built-in defaults < a `config.toml` file < process environment variables**. Every
historical `A2KAY_*` environment name SHALL remain a valid override, so a deployment
configured entirely by environment (with no `config.toml`) behaves identically to before
this layer existed.

#### Scenario: environment overrides the file overrides the default

- **GIVEN** a field with a built-in default, a value in `config.toml`, and an `A2KAY_*` env var
- **WHEN** settings are resolved
- **THEN** the environment value wins
- **AND** with the env var unset, the `config.toml` value wins over the default

#### Scenario: pure-environment configuration is unchanged

- **GIVEN** no `config.toml` on disk and the `A2KAY_*` vars set as today
- **WHEN** settings are resolved
- **THEN** the effective configuration matches the pre-layer environment-only behavior

### Requirement: Secrets never resolve from the config file

Credential settings (`A2KAY_TOKEN`, `A2KAY_SPOKE_*`) SHALL resolve only from the environment
or a secrets directory, never from `config.toml`, and SHALL be redacted by the diagnostic
verbs. Non-secret knobs (vault path, inbox directory, sync mode, instance) MAY live in
`config.toml`.

#### Scenario: a token in the config file is ignored

- **GIVEN** a `config.toml` that (wrongly) contains a token field
- **WHEN** settings are resolved
- **THEN** the token is not taken from the file; only env / secrets-dir supplies it

### Requirement: Paths resolve natively per OS, split by kind

a2kay SHALL resolve filesystem locations via `platformdirs`, splitting config
(hand-editable), derived/rebuildable data, state/logs, and runtime sockets into distinct
per-OS-native directories, each namespaced by instance. `A2KAY_CONFIG_HOME` SHALL remain an
explicit override of the config root. Derived/rebuildable data SHALL NOT resolve under the
config directory.

#### Scenario: config and data are distinct locations

- **WHEN** the path resolver is asked for the config dir and the data dir
- **THEN** they are different directories, each namespaced by the active instance
- **AND** `A2KAY_CONFIG_HOME`, when set, overrides the config root

#### Scenario: a legacy config directory is adopted once

- **GIVEN** a legacy `~/.config/a2kay/<instance>/` and no directory at the new resolved path
- **AND** `A2KAY_CONFIG_HOME` is not set
- **WHEN** a2kay starts
- **THEN** the legacy configuration is adopted at the new location

### Requirement: The effective configuration is inspectable

a2kay SHALL expose CLI-only diagnostics: `config path` prints the resolved config-file
location for the active instance, and `config show --sources` prints the effective settings
with each field tagged by its origin layer (default / file / environment / secrets), secrets
redacted. These are off the agent MCP surface.

#### Scenario: config show reports per-field origin

- **GIVEN** one field set by env and another left at its default
- **WHEN** `config show --sources` runs
- **THEN** the env-set field is tagged as environment-sourced and the other as default
- **AND** any secret value is redacted
