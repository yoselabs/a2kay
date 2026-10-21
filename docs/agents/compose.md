# Compose conventions

Stack: compose. a2kay has one compose file, `compose.yml`, and it is a deploy input: the image
workflow (`.github/workflows/image.yml`) publishes it under the image's tag and the homelab runs it
(ADR 0066; homelab `docs/runbooks/onboard-app-repo.md`). How to run and operate the container is in
[docs/shared-server.md](../shared-server.md), "Run it in a container". This file is what to know
before changing `compose.yml` or the `Dockerfile`.

## Tools per role

The `Dockerfile` is checked by `just images` (in `just check`): every image it pulls is pinned by
digest (`tools/check_dockerfile_pins.py`, a blueprint recipe the repo owns), hadolint passes it
(`.hadolint.yaml` says why each ignored rule is ignored) and dockerfmt finds it formatted
(`dockerfmt -w -n Dockerfile` rewrites it). The same step checks `compose.yml`:

| role | tool (pinned in mise.toml) | fix |
|---|---|---|
| lint | dclint `--max-warnings 0` (`.dclintrc` holds any disabled rule with its reason; none is) | edit the file |
| format | yamlfmt `-lint` (`.yamlfmt.yaml`) | `yamlfmt compose.yml` |
| schema | `docker-compose config --no-interpolate -q` (`just compose-check`; the standalone Compose binary, no daemon) | edit the file |
| pins | every `image:` is `name:tag@sha256:<64 hex>` (`just compose-check`), except a2kay's own image (rules below) | `crane digest <image:tag>` |
| spelling | typos (`typos.toml`), in `just spell` | edit the word, or add it to `typos.toml` with its reason |

prek hooks run hadolint, dockerfmt, dclint, yamlfmt, `compose-check` and typos per commit on the
staged files. Dependabot (`.github/dependabot.yml`) proposes the base-image digest and action bumps.
How the build caches, and how to read it, is in [docs/shared-server.md](../shared-server.md),
"Build speed".

## Rules

| rule | why |
|---|---|
| a2kay's own image is `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?…}`, never a digest | The deploy sets the tag CI built, so the compose and the image come from one commit; the image is built after the commit, so no digest exists to write. `compose-check` exempts exactly this reference |
| Any other image is `name:tag@sha256:<64 hex>` | A tag moves; a digest is the image that was tested |
| A base image in the `Dockerfile` is pinned by tag and digest | A tag moves; a digest is the image the smoke run tested |
| The dependency layer reads only the `lock` stage's export, never `pyproject.toml` or `src/` | Anything else it reads rebuilds every dependency when that changes; the workflow's cache check fails such a build |
| A build arg that changes per commit (`A2KAY_BUILD_*`) is declared after the last layer | An `ARG` invalidates every step after its first use, on every commit |
| Every deployment value is `${NAME:?<what breaks without it>}`; no value is written in the file | The file is published; `:?` fails the deploy when a value is missing |
| No `build:`, no `ports:`, no bind mount | `compose publish` refuses `build:` and does not carry bind-mounted files; the homelab's overlay adds what names its fleet |
| A volume is a named key (`vault`, `config`, `models`); the homelab names it `a2kay_<key>` | Renaming a key orphans the data in the old volume |
| A new variable or volume is added to docs/shared-server.md's tables in the same change | That section is the contract the homelab placement is written against |
