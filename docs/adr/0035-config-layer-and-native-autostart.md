---
id: 0035
title: Typed config layer + native single-layer autostart per OS
statement: A typed config.toml the app resolves itself (env vars override, platformdirs paths), and a static native autostart per OS (launchd, systemd user, Task Scheduler) with no app-level supervisor.
concerns: [config]
status: proposed
decided_by: owner
updated: 2026-07-26
---

# 0035 — Typed config layer + native single-layer autostart per OS

## Decision

In the context of making a2kay's configuration reproducible and its autostart native across all four deployment targets it must run in — macOS desktop, Linux, Windows, and server/container — and facing the trigger that the macOS LaunchAgent plist is app-generated but **hardcodes a subset of `A2KAY_*` env** (only `A2KAY_VAULT`), so adding a knob like `A2KAY_INBOX_DIR` requires hand-editing a file that the next `install` silently wipes, we decided to **invert the model: the app self-resolves a typed `config.toml` (env vars remain overrides), located per-OS via `platformdirs`, and each platform's autostart artifact becomes a static template carrying at most a `--config-home`/`--instance` pointer — never config**, and to **collapse the app-level supervisor everywhere (the OS restart mechanism is the supervisor)**, because four independent research tracks converged on "config file as source of truth + env override, autostart shim points the process at the file" as the dominant pattern in battle-tested cross-platform daemons (Tailscale, Syncthing, rclone, Caddy — with Ollama's env-only design being the counter-example that reproduces exactly a2kay's friction), and because launchd `KeepAlive` / systemd `Restart=` / Task Scheduler restart-on-failure each already supervise better than a Python loop — **accepting that config now lives per-OS-native (a deliberate move of the macOS default from `~/.config` to `~/Library/Application Support`) and that this lands as a sequence: the config layer first, then one native autostart installer per OS.**

### 1. Config engine — file-first, env-override, typed

- One `Settings(BaseSettings)` schema (**pydantic-settings v2**). Precedence: **built-in defaults < `config.toml` < process env**. Env keeps winning, so server/12-factor and container overrides lose nothing.
- Every current `A2KAY_*` name stays a valid env alias → migration is non-breaking and incremental (call sites swap `os.environ.get` for `settings.<field>` over time).
- **Secrets stay out of the file:** `A2KAY_TOKEN`, `A2KAY_SPOKE_*` are env / `secrets_dir` only. Non-secret knobs (vault, inbox dir, sync mode, instance) live in `config.toml`.

### 2. Paths — `platformdirs`, native per-OS, split by kind

| Kind | resolver | macOS | Linux | Windows |
|---|---|---|---|---|
| config (`config.toml`, hand-editable) | `user_config_dir` | `~/Library/Application Support/a2kay/<instance>/` | `~/.config/a2kay/<instance>/` | `%LOCALAPPDATA%\a2kay\<instance>\` |
| derived/rebuildable (graph db, index, caches) | `user_data_dir`/`user_cache_dir` | native | `~/.local/share`,`~/.cache` | `%LOCALAPPDATA%` |
| state/logs | `user_state_dir`/`user_log_dir` | native | `~/.local/state` | native |
| runtime sockets/pid | `user_runtime_dir` | native | `$XDG_RUNTIME_DIR` | native |

- `A2KAY_CONFIG_HOME` stays the explicit override (containers pin + mount it; tests inject it; instances map to a single `<instance>` path segment under the root).
- **Deliberate behavior change:** macOS config default moves `~/.config` → `~/Library/Application Support`. Applied **uniformly** (never half-per-OS). A one-time migration shim + `a2kay config path` mitigates.
- Fixes the latent bug: derived data + logs stop living under config-home.

### 3. Autostart — native, single-layer, config-free artifacts

The app-level supervisor is **removed**; the OS restart mechanism is the supervisor. Every artifact is a **static template** launching `a2kay serve` for one instance; it carries at most `--config-home`/`--instance`, never a knob.

```
macOS   → per-user LaunchAgent, launchctl bootstrap gui/$UID, RunAtLoad+KeepAlive.
          launchd supervises `serve` directly; the rumps menubar demotes to an
          OPTIONAL sidecar (talks to serve over HTTP), honoring "core imports
          without the desktop extra." SMAppService rejected (needs notarized .app).
Linux   → systemd USER service, templated a2kay@.service, Restart=on-failure,
          loginctl enable-linger for headless. No app supervisor.
Windows → Task Scheduler per-user logon task (no admin), restart-on-failure.
          `serve` MUST exit non-zero on abnormal termination. WinSW only for
          pre-login/server; never pywin32. Startup-folder = no-restart fallback.
server  → Docker (exists): env via -e, vault/derived as volumes. Unchanged.
```

- Management: one `a2kay serve install|uninstall|status` verb dispatching to the native mechanism per OS from static templates, mirroring the existing `owner_login_item.py` shape (pure render fn + injected runner → unit-testable without touching real launchd/systemd/schtasks).

### 4. Diagnostics from day one

`a2kay config path` (print the resolved file location) and `a2kay config show --sources` (effective config + which layer each field came from) — mandatory, because four native paths + a precedence chain is otherwise a support burden (the prior-art risk).

## Context

Surfaced from the inbox work (ADR 0034 / attachment-ingestion): setting `A2KAY_INBOX_DIR` had no home. The daemon's launchd plist is rendered by `owner_login_item.py::render_plist` with `environment = {"A2KAY_VAULT": ...}` — two of ~14 `A2KAY_*` knobs. `install()` overwrites the plist every run, so any hand-added key is wiped. a2kay's config today is **env-vars only**: no file, no `platformdirs`, no central loader; each call site does `os.environ.get("A2KAY_...")`. Deployments: macOS (launchd LaunchAgent → a rumps menubar supervisor → `serve` child), server (Docker image, `-e` env, volumes). Linux and Windows are greenfield.

Four parallel research passes (full reports in `docs/research/0035-config-autostart.md`):

- **macOS:** keep the per-user LaunchAgent (`launchctl bootstrap gui/$UID`, not deprecated `load`). `SMAppService` rejected — it needs a signed, notarized `.app` bundle and can't model `uv`-run + multi-instance. The two-layer supervisor is largely redundant: launchd `KeepAlive` is the supervisor; the menubar should demote to an optional sidecar talking to `serve` over HTTP. Config belongs in a file the plist merely points at, not in the plist.
- **Linux:** systemd **user** service, templated `a2kay@.service`, `loginctl enable-linger` for headless-before-login. `Restart=on-failure` makes the app supervisor redundant — one process layer, not two. Unit is config-free; `EnvironmentFile=` or (better) app-self-resolution. XDG split: config in `~/.config`, rebuildable data in `~/.local/share`/`~/.cache`, runtime sockets in `$XDG_RUNTIME_DIR` — a2kay currently wrongly dumps derived data + logs under config-home.
- **Windows:** **Task Scheduler** per-user logon task — the only option that is no-admin + autostart + restart-on-failure + declarative. `pywin32` rejected (venv-hostile, needs admin); WinSW only for pre-login/server; Startup-folder is the no-restart fallback. Env injection is genuinely hostile on Windows (racy `HKCU\Environment`), which **decisively tips the design to app-self-resolves-a-file**. `serve` must **exit non-zero on abnormal termination** or the scheduler treats exit-0 as "done" and won't relaunch.
- **Prior art:** the dominant pattern is **config file (source of truth) + env override, shim points at the file** (Syncthing/rclone/Caddy/Tailscale-conffile); Ollama's env-only forces per-OS ceremony to set each var — a2kay's exact friction. Format = **TOML** (typed; avoids YAML's implicit-coercion footguns; `tomllib` stdlib). Location = **`platformdirs`** native-per-OS (Syncthing model) over forced-XDG (rclone model). Loader = **pydantic-settings v2** (layered `defaults < TOML < env`, one typed schema, keep `A2KAY_*` env aliases for non-breaking migration). Secrets (`A2KAY_TOKEN`, `A2KAY_SPOKE_*`) stay env / `secrets_dir`, never in the file.

## Sequencing (this is a series, not one change)

1. **`typed-config-layer` (FIRST — the foundational change, and the one that fixes the trigger).** pydantic-settings `Settings` schema, `platformdirs` path resolution with the kind-split, `config.toml` resolution, `A2KAY_*` env aliases, the macOS path move + migration shim, `a2kay config path`/`show`. No autostart change yet — but the plist can immediately stop hardcoding knobs because the app now self-resolves them.
2. **`macos-autostart-refactor`** — plist carries identity only; collapse supervisor; menubar → sidecar.
3. **`linux-systemd-installer`** — `a2kay@.service` + `serve install` for Linux.
4. **`windows-taskscheduler-installer`** — Task Scheduler task + `serve install` for Windows + the non-zero-exit discipline.
5. Docker: minor alignment only (already env + volumes).

## Consequences

- **Positive:** the trigger dies at the root — adding any knob is a `config.toml` line on every platform, never a hand-edit; native autostart per OS; one typed schema; the two-layer supervisor (a maintenance liability) is gone; the derived-data path bug is fixed.
- **Costs / risks:** a real dependency (`pydantic-settings`, `platformdirs`); a migration window where two config systems coexist (env-first precedence keeps old deployments working); the macOS path move is a visible behavior change (mitigated by shim + `config path`); Windows needs the exit-code discipline wired into `serve`; precedence confusion is real (mitigated by `config show --sources`).
- **Rejected:** `SMAppService` (needs notarized `.app`); `pywin32` service (venv-hostile, admin); NSSM (abandoned); env-only à la Ollama (reproduces the friction); forced-XDG everywhere (loses native feel the owner asked for); keeping the app-level supervisor off macOS (the OS does it better).

## History

- 2026-07-26: proposed (owner). Settled from a four-track research loop (macOS / Linux / Windows / prior-art), not yet accepted. Awaiting owner sign-off before implementation.
