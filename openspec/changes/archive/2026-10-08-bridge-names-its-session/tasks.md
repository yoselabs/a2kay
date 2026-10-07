## 1. One name and one session per bridged client

- [x] 1.1 Test e2e: a client named `claude-code` through the bridge writes twice; both audit rows are `mcp:claude-code` with one session.
- [x] 1.2 Test: a commit names its session.
- [x] 1.3 Bridge headers; resolver reads them; `A2kay-Session` trailer.
- [x] 1.4 `make check` green; restart the daemon (the bridge runs per client session).
