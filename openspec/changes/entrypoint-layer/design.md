## Decisions

### D1 — The stack

```
entrypoints   serve · __main__ · cli · jobsdk · mcp · owner · menubar · bootstrap.jobs
app
routers
services
wire | transport
core
```

The entrypoint layer is declared with import-linter's non-independent sibling syntax: its
members may import one another (`__main__` imports `serve`, `menubar` imports `owner`), but
nothing below may import any of them. `wire` and `transport` are independent siblings.

### D2 — What moves

| from | to |
|---|---|
| `mcp/asgi.py` | `transport/asgi.py` |
| `mcp/endpoint.py` | `transport/endpoint.py` |
| `mcp/spoke_auth.py` | `transport/spoke_auth.py` |
| `owner/token.py` | `transport/server_token.py` |
| `owner/version.py` | `transport/version.py` |
| `services/jobs/ctx.py` | `jobsdk/ctx.py` |
| `jobsdk.py` | `jobsdk/main.py` + `jobsdk/__main__.py` |

`python -m a2kay.jobsdk <job>` keeps working through `jobsdk/__main__.py`.

### D3 — No shims

Old module paths are deleted. The one external reader is a vault's copy of a bundled job,
which imports the ctx type under `TYPE_CHECKING` only.

### D4 — The package root imports nothing

`a2kay/__init__.py` re-exported `build_components`, so importing any a2kay module — a job's
`a2kay.core.uri`, the CLI's first line, `transport.version` reading `__version__` — first
loaded the composition root and every service behind it. Nothing used the re-export;
`routers/meta.py` already read installed metadata to avoid it. The root now holds only
`__version__`, and both version readers use it.
