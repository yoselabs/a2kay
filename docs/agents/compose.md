# Compose conventions

Stack: compose. a2kay has one compose file, `compose.yml`, and it is a deploy input: the image
workflow (`.github/workflows/image.yml`) publishes it under the image's tag and the homelab runs it
(ADR 0066; homelab `docs/runbooks/onboard-app-repo.md`). How to run and operate the container is in
[docs/shared-server.md](../shared-server.md), "Run it in a container". This file is what to know
before changing `compose.yml` or the `Dockerfile`.

## Tools per role

The shelf's compose and dockerfile roles (Docker's schema check, dclint, hadolint, digest pins,
an updater) are not in `just check` yet: `just blueprint` lists each as not set up. Until they are,
the workflow is the check: a broken file fails its build, smoke run or `compose publish`.

## Rules

| rule | why |
|---|---|
| a2kay's own image is `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?…}`, never a digest | The deploy sets the tag CI built, so the compose and the image come from one commit |
| A base image in the `Dockerfile` is pinned by tag and digest | A tag moves; a digest is the image the smoke run tested |
| Every deployment value is `${NAME:?<what breaks without it>}`; no value is written in the file | The file is published; `:?` fails the deploy when a value is missing |
| No `build:`, no `ports:`, no bind mount | `compose publish` refuses `build:` and does not carry bind-mounted files; the homelab's overlay adds what names its fleet |
| A volume is a named key (`vault`, `config`, `models`); the homelab names it `a2kay_<key>` | Renaming a key orphans the data in the old volume |
| A new variable or volume is added to docs/shared-server.md's tables in the same change | That section is the contract the homelab placement is written against |
