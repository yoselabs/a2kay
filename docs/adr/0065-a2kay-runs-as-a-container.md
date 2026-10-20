---
id: 0065
title: a2kay runs as a container — one vault, one server, open behind a network
statement: A public image serves one vault; it clones into an empty volume, keeps models in a volume, says on /healthz what it waits for, and runs tokenless only when told the network is the boundary.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-10-20
---

# 0065 — a2kay runs as a container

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
6. **Auth is the token, or explicitly the network.** The image keeps the agent-token gate by
   default. `A2KAY_AUTH=network` turns it off, loudly at start, for a deployment where a private
   network and a login in front of it are the boundary: the owner's homelab runs it on a network
   only the MCP gateway (Google login) and the devbox join, with no published port.
   Host/Origin protection is on either way.
7. **Images are built per push and deployed at once.** Every push to `main` builds an image tagged
   `sha-<short>` (dependencies in a layer cached on `uv.lock`, the source in its own layer) and
   deploys it without waiting for the CI gate, which still runs beside it; `just check` before the
   push is Done. Rollback is redeploying an earlier tag. The image records its commit, so version
   skew is decidable.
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
- **Deploying only after the CI gate**: 15–19 minutes per push in an active phase, for a check the
  push already passed on the dev box. Add it back (`needs: check`) when the cadence slows.
- **The gateway presenting the agent token**: a field to add to the gateway for a secret that
  guards nothing the network does not already guard.
- **A private image with a registry credential on the host**: the homelab pulls anonymously; a
  public image of an Apache-2.0 project with no real data in it costs nothing.

## Consequences

- Contradicts ADR 0044's "restarts are rare (upgrades only)" while every push deploys: each
  deploy ends every MCP session and clients reconnect. Accepted for the active phase; a warm
  restart (index kept in its volume) stays inside the 15 s window 0044 sets.
- Answers a2kay-fef's Docker case: clone-or-refuse, never init.
- Supersedes nothing; ADR 0035's typed config layer stays proposed, the container reads env.

## History

- 2026-10-20: accepted (grilling with the owner: homelab on sol, phone through the MCP gateway).
