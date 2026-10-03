## 1. Tests first

- [x] 1.1 `token --header-json` from an unrelated folder prints the instance's header object
- [x] 1.2 Bridge e2e: stdio client → `a2kay bridge` subprocess → real server; tools listed, entity read
- [x] 1.3 Bridge down without a login item: non-zero exit, empty stdout, stderr names the fix
- [x] 1.4 `ensure_up`: down + loaded login item → kickstart, then up; never loaded → no kickstart

## 2. Implementation

- [x] 2.1 `owner/bridge.py`: `ensure_up`, `run_bridge` (FastMCP proxy over stdio)
- [x] 2.2 CLI: `bridge`, `token --header-json`, `--instance`
- [x] 2.3 `make check` green

## 3. Owner machine

- [ ] 3.1 Claude Code `headersHelper` → `a2kay token --header-json`; Desktop → `a2kay bridge`; delete the two scripts; both connect
