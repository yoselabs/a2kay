## 1. Tests first

- [x] 1.1 Menu model: vault and inbox lines with `~`; `Inbox: off`
- [x] 1.2 Client detection: installed / connected / not installed per client, unreadable config = not connected
- [x] 1.3 Menu model: skew line only when skewed; status line without the reason
- [x] 1.4 Build identity unchanged by a docs-only commit (temp git repo)

## 2. Implementation

- [x] 2.1 `owner/clients.py`
- [x] 2.2 `state_view.menu_model` new lines; `app.py` items, Finder open on click
- [x] 2.3 `version.build_identity` counts package commits
- [x] 2.4 `make check` green

## 3. Owner machine

- [ ] 3.1 Restart the menu bar; the rows show; a docs-only commit leaves ● alone
