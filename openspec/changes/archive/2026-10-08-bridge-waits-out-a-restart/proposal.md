## Why

Agents lost their a2kay connection every time the server restarted (a2kay-p0h0.5). Measured: a warm
restart answers again in 4.7 s. A direct-HTTP client (Claude Code's setup) whose call lands in that
window gets ConnectError and its session is dead until a manual reconnect. A bridged client
recovers on the next call, because the bridge opens a server session per request, but the call made
during the window still fails.

## What Changes

- A call the bridge forwards while the server refuses connections waits up to 60 s for it to
  accept them, then goes through. Only a refused connection waits: a refused token or any other
  failure returns at once.

## Impact

- `owner/bridge.py`; `httpx` becomes a declared dependency (the bridge recognises its ConnectError).
- Direct-HTTP clients are unchanged; moving Claude Code onto the bridge is the owner's call.
