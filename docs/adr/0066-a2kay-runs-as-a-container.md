---
id: 0066
title: a2kay runs as a container — one vault, one server, no token, a network boundary
statement: A public image serves one vault, clones into an empty volume, keeps models in a volume, reports its wait on /healthz, and holds no token: the network is the boundary.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-12-30
---

# 0066 — a2kay runs as a container

## Decision

1. **One image, one vault, one server.** The image is a product artifact anyone can run, not a
   homelab wrapper: no menu bar, no launchd. A second vault is a second container. One server per
   vault is the aim: two servers pushing one remote is a conflict lock waiting to happen. Whether
   the Mac's menu-bar server retires is the owner's call, later.
2. **Restart is the container's.** `restart: unless-stopped` replaces the menu bar's supervisor;
   `docker stop` (SIGTERM, graceful) replaces Quit; stdout replaces `daemon.log`. Operator acts
   (`sync`, `admin trust_vault`, resolving a conflict lock) go through `docker exec a2kay …`.
3. **An empty vault volume is cloned, never initialised.** With `A2KAY_VAULT_REMOTE` and
   `A2KAY_VAULT_SSH_KEY` set and the volume empty, the server clones (LFS included) over that
   key and serves it. A volume that holds a vault is served as is. An empty volume without a
   remote is refused, never scaffolded. After the clone, sync fetches, merges and pushes over the
   same key. The key is a GitHub deploy key with write access to the one vault repository, and
   arrives as an environment variable: the deployment, not the vault, owns the credential.
4. **Models live in their own volume, never in the image.** At start the server checks them and
   downloads what is missing, at pinned revisions, as a readiness stage; `a2kay models pull` does
   the same ahead of time. A later image reuses the volume. Search itself never downloads: a
   missing model is a readiness stage, not a fallback.
5. **`/healthz` says what the server is waiting for.** 200 when ready; 503 with the stage
   otherwise (cloning the vault, pulling models, indexing n of m, conflict lock on k files),
   answered from the first second the process runs. The container's healthcheck reads it, so a
   deploy never reports ready for a server that cannot search. The same stages are logged to
   stdout at info as they start, progress and end, so `docker logs` tells the startup too. A vault
   whose recorded format is not this a2kay's is refused with its reason in both; migrations stay
   manual.
6. **The network is the auth boundary; the server holds no token.** Locally the server binds
   loopback; remotely a private network and a login in front of it (the owner's homelab: only the
   MCP gateway with Google login and the devbox join, no published port) decide who reaches it.
   Host/Origin protection stays on for the agent surface and the CLI endpoint.
7. **A push to main that changes image inputs builds, publishes and deploys the image** through
   `.github/workflows/image.yml` (ADR 0094); a docs-only push builds, publishes and deploys nothing. Checks stay local:
   run the full `just check` before publishing source (ADR 0079). Keep the image's commit identity;
   an authorized rollback dispatches the same workflow with an earlier compatible commit.
8. **No vault jobs run on the server for now.** Its vault stays untrusted, so no job needs an LLM.
   When one does, it reaches the homelab's LLM gateway as `openai-compatible`.

## Why

- The owner wants a2kay from the phone (through the MCP gateway) and from the Claude sessions on
  the devbox, both on the same host, served from one always-on place.
- Rebuilding is the cost the owner worried about; a cached build changes one small layer, and
  models outside the image keep both the build and the pull small.
- The menu bar's buttons were a supervisor and a clipboard; a container runtime already is the
  first, and the second is not needed when the client connects through a gateway.

## Rejected

- **A runner image that installs the latest a2kay at start**: what runs is no longer answerable
  from the tag, every start needs the network and a credential for the private repository, and
  rollback is pinning by hand.
- **Wheels on an index (PyPI, a private one)**: an image would still pin a version, so it adds a
  publish step and removes none; GitHub Packages has no Python registry.
- **Models baked into the image**: a 2–3 GB image per push, and the embedder's weights would be
  redistributed under the Gemma terms in a public image.
- **The gateway presenting the agent token**: a field to add to the gateway for a secret that
  guards nothing the network does not already guard.
- **A private image with a registry credential on the host**: the homelab pulls anonymously; a
  public image of an Apache-2.0 project with no real data in it costs nothing.

## Consequences

- Image-input pushes to main trigger upgrades (ADR 0094); each restart ends MCP sessions and clients reconnect.
  A warm restart (index kept in its volume) stays inside the 15 s window ADR 0044 sets.
- Answers a2kay-fef's Docker case: clone-or-refuse, never init.
- Supersedes nothing; ADR 0035's typed config layer stays proposed, the container reads env.

## History

- 2026-12-30: operative decision 7 and consequences reconciled with ADR 0094; the superseded manual-release policy remains below.

- 2026-10-20: accepted (grilling with the owner: homelab on sol, phone through the MCP gateway).
- 2026-11-09: ADR 0079 retires automatic image publishing/deployment; local checks remain mandatory.
- 2026-11-28: ADR 0094 restores decision 7's automatic releases (every push to main deploys).
- 2026-11-10: decision 6 amended (a2kay-8760): the agent and CLI tokens and `A2KAY_AUTH` are removed. The CLI endpoint gains Host/Origin protection in their place.
