<!-- shelf-template: compose 26155ab281e7 -->
# Compose conventions

Stack: compose (Docker Compose files). The gate is `just check`; this file is what to know before changing a compose file.

## Tools per role

| role | tool | configured in |
|---|---|---|
| types | `docker compose -f <file> config --no-interpolate -q` per file: Docker's own schema check, no daemon, no env needed | the gate recipe |
| linter | dclint `--max-warnings 0` (its default exit is 0 on warnings) | `.dclintrc`, each disabled rule with a reason |
| dependencies | every `image:` is `name:tag@sha256:<digest>`: the tag for people, the digest for the machine | the gate recipe |
| spelling | typos with a committed config | `typos.toml` |
| hooks | prek: config check, dclint and the digest check on staged compose files | [gate.md](gate.md) |

Dockerfiles beside the compose files are linted by hadolint (the dockerfile stack's row), not here.

## Rules

| rule | why |
|---|---|
| Pin each image by tag and digest; bump with the repo's updater, then re-run `just check` | A tag moves; a digest is the image you tested |
| Never paste a secret into a compose file: reference `${VAR:?}` and keep the value in the sealed env file | The file is in git; `:?` fails fast when the value is missing |
| No `privileged: true`, host network or `docker.sock` mount without a comment saying why | Each gives the container the host |
| Publish a port on an explicit interface (`127.0.0.1:8080:80`), not bare | A bare port listens on every interface |
| A rendered or generated compose file is edited at its source | The next render overwrites a hand edit |
| Remove the obsolete top-level `version:` key | Compose v2+ ignores it and warns |

## Run

```bash
just check    # the gate: config check, dclint, digest pins
```
<!-- shelf-template: repo additions below this line survive a template update -->


a2kay has one compose file, `deploy/compose.yml`, and it is a deploy input. Every push to main builds, publishes and deploys the image (ADR 0094) through `.github/workflows/image.yml`; no check runs there (ADR 0079).
Running the container: [docs/shared-server.md](../shared-server.md), "Run it in a container"; build caching: "Build speed" there.
| | |
|---|---|
| a2kay's own image is `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?…}`, never a digest | The operator sets the tag built and tested, so the compose and the image come from one commit; the image is built after the commit, so no digest exists to write. `image-pin-exempt` exempts exactly this reference |
| The dependency layer reads only the `lock` stage's export, never `backend/pyproject.toml` or `backend/src/` | Anything else it reads rebuilds every dependency when that changes; read Docker's `CACHED` steps for the dependency layer |
| A build arg that changes per commit (`A2KAY_BUILD_*`) is declared after the last layer | An `ARG` invalidates every step after its first use, on every commit |
| Every deployment value is `${NAME:?<what breaks without it>}`; no value is written in the file | The file is published; `:?` fails the deploy when a value is missing |
| The deploy key is `${A2KAY_VAULT_SSH_KEY:-}` beside `${A2KAY_VAULT_SSH_KEY_FILE:-}`, the one `:-` among them | An ssh remote needs one of the two (an https remote needs none), which `:?` cannot say; the server refuses an ssh remote with neither, both set, and an unreadable or empty file, at start. The file form keeps the key out of `docker inspect` |
| The service has a `logging:` cap and `mem_limit` with `memswap_limit` | An unrotated stdout fills the disk; a server with no limit takes the host down with it. The numbers are measured in docs/shared-server.md, "Running on a VPS" |
| The image's `HEALTHCHECK` start period outlasts the slowest rebuild | A healer restarts an `unhealthy` container, and a restart during a rebuild begins it again; see the same section |
| No `build:`, no `ports:`, no bind mount | `compose publish` refuses `build:` and does not carry bind-mounted files; the homelab's overlay adds what names its fleet |
| A volume is a named key (`vault`, `config`, `models`); the homelab names it `a2kay_<key>` | Renaming a key orphans the data in the old volume |
| A new variable or volume is added to docs/shared-server.md's tables in the same change | That section is the contract the homelab placement is written against |
