# syntax=docker/dockerfile:1.27.1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e
#
# The a2kay image (ADR 0066): one server for one vault. The vault, the config home (the
# derived indexes, the token and the trust store live under it) and the models are volumes,
# never layers. Built per push by .github/workflows/image.yml; run by compose.yml.
#
# Layers, from the most stable: the OS packages; the dependencies, rebuilt only when the
# runtime dependency set changes (`lock` below), not on every pyproject.toml edit; the
# project's source, rebuilt per push. A code-only push rebuilds the last three small layers.
# A build that rebuilt the dependency layer although uv.lock and this file did not change missed its cache (ADR 0066 decision 7).

ARG PYTHON_IMAGE=python:3.12.15-slim-trixie@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168

FROM ${UV_IMAGE} AS uv

# ── lock: the runtime dependency set, exactly, as one file ───────────────────────────────
# pyproject.toml changes far more often than the dependencies do (the linters' settings live
# in it), and uv.lock changes with dev-only tools too. This export holds only what the image
# installs, and the dependency layer is keyed on its content: a commit that leaves it
# byte-identical reuses the layer. The output path is fixed: the export writes its own
# command line into the file.
FROM ${PYTHON_IMAGE} AS lock
WORKDIR /src
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    UV_PYTHON_DOWNLOADS=never uv export --locked --no-dev --no-emit-project \
    --format pylock.toml --output-file /pylock.toml >/dev/null

# ── runtime ──────────────────────────────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE}
# git + git-lfs: the vault is a git repository with LFS attachments, and the shelf packages
# are git sources; openssh-client: the clone and sync go over a deploy key; tini: PID 1 that
# forwards SIGTERM and reaps children (jobs, git). No compiler: on linux/amd64 every
# dependency is a wheel, llama-cpp-python's from its project's CPU index (pyproject.toml),
# which bundles its OpenMP runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git git-lfs openssh-client ca-certificates tini \
    && rm -rf /var/lib/apt/lists/* \
    && git lfs install --system \
    && useradd --create-home --uid 1000 --shell /usr/sbin/nologin a2kay \
    && mkdir -p /data/vault /data/config /data/models \
    && chown -R a2kay:a2kay /data
# GitHub's published SSH host keys (api.github.com/meta), so the vault's clone and sync check
# the host strictly instead of trusting whatever answers first.
RUN printf '%s\n' \
    'github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl' \
    'github.com ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIbmlzdHAyNTYAAABBBEmKSENjQEezOmxkZMy7opKgwFB9nkt5YRrYMjNuG5N87uRgg6CLrbo5wAdT/y6v0mKV0U2w0WZ2YB/++Tpockg=' \
    'github.com ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABgQCj7ndNxQowgcQnjshcLrqPEiiphnt+VTTvDP6mHBL9j1aNUkY4Ue1gvwnGLVlOhGeYrnZaMgRK6+PKCUXaDbC7qtbW8gIkhL7aGCsOr/C56SJMy/BCZfxd1nWzAOxSDPgVsmerOBYfNqltV9/hWCqBywINIR+5dIg6JTJ72pcEpEjcYgXkE2YEFXV1JHnsKgbLWNlhScqb2UmyRkQyytRLtL+38TGxkxCflmO+5Z8CSSNY7GidjMIZ7Q4zMjA2n1nGrlTDkzwDCsw+wqFPGQA179cnfGWOWRVruj16z6XyvxvjJwbz0wQZ75XK5tKSb7FNyeIEs4TT4jk+S4dhPeAUC5y+bDYirYgM4GC7uEnztnZyaVWQ7B381AK4Qdrwt51ZqExKbQpTUNn+EjqoTwvqNj4kqx5QUCI0ThS/YkOxJCXmPUWZbhjpCg56i+2aB6CmK2JGhn57K5mj0MNdBXA4/WnwH6XoPWJzK5Nyu2zB3nAZp+S5hpQs+p1vN1/wsjk=' \
    >/etc/ssh/ssh_known_hosts
# uv is mounted for the two installs below, never shipped: nothing in the image runs it.
# No UV_PYTHON here: for `uv pip` it names the TARGET environment, so the installs below went into
# the system Python and left the venv empty (`import llama_cpp` failed in the smoke run). The
# interpreter is named once, to `uv venv`; `uv pip` then installs into VIRTUAL_ENV.
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    VIRTUAL_ENV=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1
WORKDIR /app
# The dependency layer: every locked runtime dependency, bytecode compiled, nothing of the
# project. Built here rather than in a stage of its own, so the layer is built, pushed and
# cached once, not once in the stage and again as a copy. Owned by root: the server reads its
# code and never writes it.
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=from=lock,source=/pylock.toml,target=/tmp/pylock.toml \
    --mount=type=cache,target=/root/.cache/uv \
    uv venv --python /usr/local/bin/python3.12 /app/.venv \
    && uv pip sync --compile-bytecode /tmp/pylock.toml
# The project layer: the source and the UI, then the project itself into the venv (editable: a .pth to
# /app/backend/src, so this layer is the source and little else), with bytecode for the source only.
# The backend sits at /app/backend and the frontend beside it, as in a checkout: ui_static.ui_root finds `../../frontend/dist` from the code.
COPY backend/pyproject.toml backend/README.md /app/backend/
COPY backend/src /app/backend/src
# The owner web UI, its own top-level project: the editable install serves its committed build from /app/frontend/dist (ui_static.ui_root).
COPY frontend/dist /app/frontend/dist
RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv pip install --no-deps --editable /app/backend \
    && python -m compileall -q /app/backend/src

# The image carries the commit it was built from (ADR 0066 decision 7): the same two parts
# `git rev-list` gives in a checkout (backend/src/a2kay/transport/version.py). Last, so a new commit
# rebuilds nothing above.
ARG A2KAY_BUILD_COUNT=""
ARG A2KAY_BUILD_COMMIT=""
ENV A2KAY_BUILD_COUNT=${A2KAY_BUILD_COUNT} \
    A2KAY_BUILD_COMMIT=${A2KAY_BUILD_COMMIT}

# The container's paths, so an operator's `docker exec a2kay a2kay sync` needs no flag.
# The derived indexes live in the config home (<config>/a2kay/<instance>/): dropping that
# volume rebuilds them cold. The server holds no token: a private network and the
# login in front of it are the boundary (decision 6).
ENV A2KAY_VAULT=/data/vault \
    A2KAY_CONFIG_HOME=/data/config \
    HF_HOME=/data/models \
    A2KAY_HISTORY_REMOTE=auto
VOLUME ["/data/vault", "/data/config", "/data/models"]

# Numeric: the runtime and the volumes' owner agree without a passwd lookup (hadolint DL3066).
USER 1000:1000
EXPOSE 8000
STOPSIGNAL SIGTERM
# A cold start clones the vault, pulls the models and indexes: failures inside the start
# period do not count, and the probe runs every 5 s there so a ready server is seen at once (the first
# success ends the period). 45 min, because an autoheal restarts a container the moment it reads
# `unhealthy`, and a restart during a rebuild starts the rebuild over, for ever: the Mac's forced rebuild
# is ~5 min to ready, so a 3 to 4 times slower VPS CPU plus a clone and a 1 GB model pull is 25 to 30 min
# at worst. After ready, 10 misses 30 s apart (about 5 to 7 min, each allowed 15 s) are a hang, not a stall (the Mac has gone silent 2 min).
HEALTHCHECK --start-period=45m --start-interval=5s --interval=30s --timeout=15s --retries=10 \
    CMD ["a2kay", "health", "--port", "8000", "--timeout", "12"]
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["a2kay", "serve", "--transport", "http", "--host", "0.0.0.0", "--port", "8000"]
