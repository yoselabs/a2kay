# Compose conventions

Stack: compose. a2kay has one compose file, `compose.yml`, and it is a deploy input.
Every push to main builds, publishes and deploys the image (ADR 0094) through
`.github/workflows/image.yml`; no check runs there (ADR 0079). How to run and operate the container is in
[docs/shared-server.md](../shared-server.md), "Run it in a container". This file is what to know
before changing `compose.yml` or the `Dockerfile`.

## Tools per role

The `Dockerfile` is checked by `just images` (in `just check`): every image it pulls is pinned by
digest (blueprint's `image-pins = true`), hadolint passes it
(`.config/hadolint.yaml` says why each ignored rule is ignored) and dockerfmt finds it formatted
(`dockerfmt -w -n Dockerfile` rewrites it). The same step checks `compose.yml`:

| role | tool (pinned in mise.toml) | fix |
|---|---|---|
| lint | dclint `--max-warnings 0` (`.config/dclintrc.json` holds any disabled rule, JSON has no comments, so its reason goes in this file; none is disabled) | edit the file |
| format | yamlfmt `-lint` (`.config/yamlfmt.yaml`) | `yamlfmt compose.yml` |
| schema | `docker-compose config --no-interpolate -q` (in `just images`; the standalone Compose binary, no daemon) | edit the file |
| pins | every `image:` is `name:tag@sha256:<64 hex>` (`image-pins` in `backend/pyproject.toml`, run by `just images`), except a2kay's own image (`image-pin-exempt`; rules below) | `crane digest <image:tag>` |
| spelling | codespell (`[tool.codespell]` in `backend/pyproject.toml`), in `just spell` and `just check` | edit the word, or add it to `ignore-words-list` with its reason |

prek hooks run hadolint, dockerfmt, dclint and yamlfmt per commit on the staged files; the digest rule runs in `just images`. Dependabot (`.github/dependabot.yml`) proposes the base-image digest bumps.
How the build caches, and how to read it, is in [docs/shared-server.md](../shared-server.md),
"Build speed".

## Rules

| rule | why |
|---|---|
| a2kay's own image is `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?…}`, never a digest | The operator sets the tag built and tested, so the compose and the image come from one commit; the image is built after the commit, so no digest exists to write. `image-pin-exempt` exempts exactly this reference |
| Any other image is `name:tag@sha256:<64 hex>` | A tag moves; a digest is the image that was tested |
| A base image in the `Dockerfile` is pinned by tag and digest | A tag moves; a digest is the image the smoke run tested |
| The dependency layer reads only the `lock` stage's export, never `backend/pyproject.toml` or `backend/src/` | Anything else it reads rebuilds every dependency when that changes; read Docker's `CACHED` steps for the dependency layer |
| A build arg that changes per commit (`A2KAY_BUILD_*`) is declared after the last layer | An `ARG` invalidates every step after its first use, on every commit |
| Every deployment value is `${NAME:?<what breaks without it>}`; no value is written in the file | The file is published; `:?` fails the deploy when a value is missing |
| The deploy key is `${A2KAY_VAULT_SSH_KEY:-}` beside `${A2KAY_VAULT_SSH_KEY_FILE:-}`, the one `:-` among them | An ssh remote needs one of the two (an https remote needs none), which `:?` cannot say; the server refuses an ssh remote with neither, both set, and an unreadable or empty file, at start. The file form keeps the key out of `docker inspect` |
| The service has a `logging:` cap and `mem_limit` with `memswap_limit` | An unrotated stdout fills the disk; a server with no limit takes the host down with it. The numbers are measured in docs/shared-server.md, "Running on a VPS" |
| The image's `HEALTHCHECK` start period outlasts the slowest rebuild | A healer restarts an `unhealthy` container, and a restart during a rebuild begins it again; see the same section |
| No `build:`, no `ports:`, no bind mount | `compose publish` refuses `build:` and does not carry bind-mounted files; the homelab's overlay adds what names its fleet |
| A volume is a named key (`vault`, `config`, `models`); the homelab names it `a2kay_<key>` | Renaming a key orphans the data in the old volume |
| A new variable or volume is added to docs/shared-server.md's tables in the same change | That section is the contract the homelab placement is written against |
