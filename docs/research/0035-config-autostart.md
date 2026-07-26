# Research record — cross-platform config + native autostart (feeds ADR 0035)

Four parallel research tracks, 2026-07-26, to settle how a2kay does configuration and
autostart natively across macOS / Linux / Windows / server. Findings condensed; the value
here is the **leads** (sources) so nothing has to be re-derived. Full synthesis → ADR 0035.

## Convergent conclusion (all four tracks)

- **Config = a typed file (TOML) as source of truth + env override**, resolved by the app
  itself. Autostart artifacts stay static and carry only a `--config-home`/`--instance`
  pointer — never per-knob config. This is the dominant pattern in Syncthing, rclone, Caddy,
  Tailscale; Ollama's env-only design is the counter-example that reproduces a2kay's friction.
- **Native single-layer autostart per OS**; the OS restart mechanism replaces the app-level
  supervisor (macOS two-layer supervisor is an artifact).
- **`platformdirs`** for native per-OS paths, **`pydantic-settings v2`** for the layered
  loader (defaults < TOML < env), secrets stay env / `secrets_dir`.

## macOS
- Keep the per-user **LaunchAgent**; load via `launchctl bootstrap gui/$UID` (NOT deprecated
  `load`/`unload`). `bootout` (ignore-missing) → write → `bootstrap`; `kickstart -k` to
  reload; `launchctl print` for status.
- **`SMAppService` rejected**: needs a signed+notarized `.app` bundle at
  `Contents/Library/LaunchAgents/`, can't model `uv`-run or multi-instance.
- Collapse the two-layer supervisor: launchd `KeepAlive` → `serve` directly; menubar → optional sidecar.
- Sources: [theevilbit — SMAppService](https://theevilbit.github.io/posts/smappservice/) ·
  [Kandji — Login/Background Items](https://www.iru.com/blog/archive/macos-ventura-login-background-items) ·
  [mundobytes — LaunchAgents/Daemons](https://mundobytes.com/en/How-to-use-launchagents-and-launchdaemons-on-macOS/) ·
  [Eclectic Light — Login Item vs LaunchAgent](https://eclecticlight.co/2018/05/22/running-at-startup-when-to-use-a-login-item-or-a-launchagent-launchdaemon/) ·
  [ss64 — launchctl](https://ss64.com/mac/launchctl.html) ·
  [Homebrew PR #112 — bootstrap over load](https://github.com/Homebrew/homebrew-services/pull/112) ·
  [launchctl cheat sheet](https://gist.github.com/masklinn/a532dfe55bdeab3d60ab8e46ccc38a68) ·
  [Apple forum 748205 — bootstrap I/O error](https://developer.apple.com/forums/thread/748205) ·
  [HackTricks — Gatekeeper/quarantine + login items](https://hacktricks.wiki/en/macos-hardening/macos-security-and-privilege-escalation/macos-security-protections/macos-gatekeeper.html)

## Linux
- **systemd user service**, templated `a2kay@.service` in `~/.config/systemd/user/`,
  `WantedBy=default.target`, `Restart=on-failure`. **`loginctl enable-linger $USER`** is the
  critical headless-before-login step. `Restart=` makes an app supervisor redundant.
- Unit is config-free: `EnvironmentFile=` (no shell expansion, `chmod 600` for secrets) or
  app-self-resolution. Non-root by design (`systemctl --user`, `/run/user/<uid>`).
- **XDG split**: config `~/.config`, rebuildable data `~/.local/share`/`~/.cache`, state/logs
  `~/.local/state`, runtime sockets `$XDG_RUNTIME_DIR`. a2kay wrongly puts derived data + logs
  under config-home today.
- Sources: [ArchWiki systemd/User](https://wiki.archlinux.org/title/Systemd/User) ·
  [loginctl enable-linger (OneUptime 2026)](https://oneuptime.com/blog/post/2026-03-17-use-loginctl-enable-linger-rootless-podman/view) ·
  [Baeldung — systemd env vars](https://www.baeldung.com/linux/systemd-services-environment-variables) ·
  [systemd env files on Ubuntu (2026)](https://oneuptime.com/blog/post/2026-03-02-how-to-configure-systemd-service-environment-files-on-ubuntu/view) ·
  [platformdirs API](https://platformdirs.readthedocs.io/en/latest/api.html) ·
  [tox-dev/platformdirs](https://github.com/tox-dev/platformdirs)

## Windows
- **Task Scheduler** per-user logon task — the only option that is no-admin + autostart +
  restart-on-failure + declarative. Register via COM `ITaskService` / PowerShell
  `Register-ScheduledTask` (not hand-built `schtasks` strings — quoting hell).
- **`serve` must exit non-zero on abnormal termination**, or Task Scheduler treats exit-0 as
  "done" and won't relaunch (~1-min restart granularity). Point the task at the absolute
  `a2kay.exe`, not `uv run`.
- **Never `pywin32`** (venv-hostile `pythonservice.exe`, needs admin, `LocalSystem` can't reach
  per-user dirs). **WinSW** only for pre-login/server (maintenance mode; .NET dep). NSSM
  abandoned (2017). Startup-folder = no-restart fallback.
- Config: env injection is hostile on Windows → decisively favors app-self-resolves-a-file.
  `platformdirs` → `%LOCALAPPDATA%\a2kay\` (non-roaming — vault/index shouldn't roam).
- Sources: [winsw/winsw](https://github.com/winsw/winsw) ·
  [Servy vs NSSM vs WinSW (Jan 2026)](https://dev.to/aelassas/servy-vs-nssm-vs-winsw-2k46) ·
  [Task Scheduler RestartOnFailure](https://learn.microsoft.com/en-us/windows/win32/TaskSchd/taskschedulerschema-restartonfailure-settingstype-element) ·
  [ITaskSettings::RestartCount](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-itasksettings-get_restartcount) ·
  [platformdirs API](https://platformdirs.readthedocs.io/en/latest/api.html) ·
  [pywin32 venv incompatibility #1450](https://github.com/mhammond/pywin32/issues/1450)

## Prior art + config strategy
- Prior-art table (autostart × config): **Tailscale** (launchd/systemd/service; state file +
  `--config` JSON + env-files `/etc/default/tailscaled`, `tailscaled-env.txt`), **Syncthing**
  (launchd/systemd-user/service; single `config.xml` at native per-OS path), **Ollama**
  (env-only — the friction counter-example), **rclone** (forced-XDG `rclone.conf` + `RCLONE_*`
  env), **Caddy** (Caddyfile source-of-truth; env for substitution + Docker-secrets-as-files).
- **Format = TOML** (typed; avoids YAML implicit-coercion; `tomllib` stdlib). **Location =
  `platformdirs` native-per-OS** (Syncthing model) over forced-XDG (rclone model).
- **Loader = pydantic-settings v2** (`TomlConfigSettingsSource` + env; `settings_customise_sources`
  for defaults < TOML < env; keep `A2KAY_*` env aliases → non-breaking migration).
- **Secrets** stay env / `secrets_dir` (`/run/secrets/<name>`); Caddy steers secrets to
  files-not-Caddyfile; pydantic-settings has a first-class `secrets_dir` source.
- Ship `a2kay config path` + `config show --sources` from day one (four native paths +
  precedence chain is otherwise a support burden).
- Sources: [Tailscale — tailscaled](https://tailscale.com/kb/1278/tailscaled) ·
  [Syncthing — autostart](https://docs.syncthing.net/users/autostart.html) ·
  [Ollama — env config](https://docs.ollama.com/faq) ·
  [rclone — config file](https://rclone.org/commands/rclone_config_file/) ·
  [Caddy — running](https://caddyserver.com/docs/running) ·
  [Caddy — Docker secrets](https://caddy.community/t/how-can-i-use-docker-secrets-with-caddy-containers/15279) ·
  [pydantic-settings](https://docs.pydantic.dev/2.0/usage/pydantic_settings/) ·
  [platformdirs — explanation](https://platformdirs.readthedocs.io/en/latest/explanation.html) ·
  [TOML vs YAML (2026)](https://jsonic.io/guides/toml-vs-yaml)
