## 1. Protocol

- [x] 1.1 `services/jobs/protocol.py`; runner, spawner and jobsdk import from it

## 2. jobsdk package

- [x] 2.1 `jobsdk/` package: `main.py`, `__main__.py`, `ctx.py`; `JobCtx` exported
- [x] 2.2 Bundled jobs, samples and tests import the new path

## 3. transport

- [x] 3.1 `transport/` created from `mcp/` and `owner/` modules; importers updated

## 4. Contract

- [x] 4.1 Six layers, no `ignore_imports`; the spine-isolation exception removed
- [x] 4.3 The package root imports nothing: its `build_components` re-export made every `import a2kay.*` load the composition root (the contract caught it through `transport.version`)
- [x] 4.2 AGENTS.md and docs name the new paths; `openspec validate --strict`; `make check`
