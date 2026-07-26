# Design — the typed config layer

Grounded in ADR 0035 and the four research reports (`docs/research/0035-config-autostart.md`). This change
is the foundation; the per-OS autostart installers are separate follow-on changes.

## D1 — pydantic-settings, not a hand-rolled loader or dynaconf

a2kay already leans on pydantic. pydantic-settings v2 IS the layered loader we're missing:
a `TomlConfigSettingsSource` plus env, with `settings_customise_sources` giving the exact
precedence we want — **defaults < TOML < env**. One typed schema validates all layers.
dynaconf adds a second, untyped config paradigm; plain `os.environ` is the status quo we're
replacing. Env keeps winning, so no server/container deployment regresses.

## D2 — env aliases make migration non-breaking

Each `Settings` field declares its existing `A2KAY_*` name as the env alias
(`A2KAY_VAULT` → `vault`, `A2KAY_INBOX_DIR` → `inbox_dir`, ...). On day one, with no
`config.toml` present and env still set exactly as today, behavior is identical. Call sites
migrate from `os.environ.get("A2KAY_X")` to `settings.x` one at a time; until a site is
migrated it still reads env, and env still wins, so the two coexist safely. This is why the
change can land without a flag-day rewrite.

## D3 — platformdirs computes paths; the kind-split is the point

`platformdirs` returns native per-OS locations AND honors the `XDG_*`/`A2KAY_CONFIG_HOME`
overrides for free. The value is not just "native config path" but the **split by kind** the
research flagged: config (small, hand-editable, backed up) must not share a directory with
derived data (large, rebuildable, disposable) or runtime sockets (tmpfs, per-session). a2kay
currently violates this by putting derived data + logs under config-home. The resolver
exposes `config_dir` / `data_dir` / `state_dir` / `runtime_dir`, each `/<instance>`-suffixed.

## D4 — the macOS path move is deliberate and uniform

Adopting platformdirs moves the macOS config default from `~/.config/a2kay` to
`~/Library/Application Support/a2kay`. This is a visible behavior change and the one real
cost. Two guardrails: (1) it is applied **uniformly** — we never do native-on-Windows but
XDG-on-macOS, which would reintroduce the per-OS mess; (2) a one-time migration shim: on
startup, if the new config dir is absent but a legacy `~/.config/a2kay/<instance>/` exists,
move (or copy-and-note) it, and `a2kay config path` always prints the resolved truth.
`A2KAY_CONFIG_HOME` short-circuits all of this for anyone who wants an explicit path.

## D5 — secrets never enter the file

Tokens are the one thing that must not land in a hand-editable, backed-up `config.toml`.
`A2KAY_TOKEN` and `A2KAY_SPOKE_*` resolve from env or a `secrets_dir` source
(`/run/secrets/<name>`, the Docker/systemd-credentials convention pydantic-settings supports
natively) — the same schema, a documented split. `config show` must redact them.

## D6 — diagnostics are not optional

Four native paths plus a three-layer precedence chain is a support burden unless the tool can
answer "where is my config?" and "why is this value what it is?". `a2kay config path` prints
the resolved config file location for the active instance. `a2kay config show --sources`
prints the effective settings with each field tagged by origin (default / file / env /
secrets), secrets redacted. These ship with the layer, not later.

## Scope boundary

No autostart artifact changes here. But once `serve` self-resolves config, the existing macOS
plist renderer can drop its hardcoded `environment` dict down to identity only — that cleanup
rides in the `macos-autostart-refactor` change (ADR 0035 step 2), not this one.
