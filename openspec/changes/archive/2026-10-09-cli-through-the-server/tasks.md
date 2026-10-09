## 1. Server
- [x] 1.1 `cli.token` beside `agent.token` (`resolve_cli_token`)
- [x] 1.2 `build_cli_server`: every verb under `<router>_<verb>`; calls marked principal `cli` by the endpoint
- [x] 1.3 serve binds it on loopback, writes `cli.url`, removes it at stop

## 2. CLI
- [x] 2.1 flags from router classes, no vault opened
- [x] 2.2 owner conflict → call through the endpoint; version check; wait for `cli.url`; error envelope → exit code
- [x] 2.3 `a2kay sync` and "Sync now" call `admin_sync` through the endpoint

## 3. Delete
- [x] 3.1 reader mode and read-only store opens
- [x] 3.2 sync request file

## 4. Docs
- [x] 4.1 ADR 0040 §9, ADR 0044 follow-up, glossary if needed
