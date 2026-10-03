## 1. Tests first

- [x] 1.1 Install with an inbox folder writes `A2KAY_INBOX_DIR`; without one writes none
- [x] 1.2 CLI `--inbox` reaches the plist

- [x] 1.3 `PATH` includes the folder holding `claude`

## 2. Implementation

- [x] 2.1 `login_item.install(inbox_dir=…)`, CLI `--inbox`, menu bar passes `A2KAY_INBOX_DIR` from its environment
- [x] 2.2 `make check` green

## 3. Owner machine

- [x] 3.1 Create `~/Documents/Drop/Inbox`, reinstall the login item with `--inbox`, the adopt sweep reports the folder
