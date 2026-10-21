# syntax=docker/dockerfile:1.27.1
#
# The a2kay image (ADR 0066): one server for one vault. The vault, the config home (the
# derived indexes, the token and the trust store live under it) and the models are volumes,
# never layers. Built per push by .github/workflows/image.yml; run by compose.yml.
#
# Layers, from the most stable: the OS packages; the dependencies, rebuilt only when uv.lock
# changes (`deps` stage, copied in as one layer); the project's source, rebuilt per push.

ARG PYTHON_IMAGE=python:3.12.15-slim-trixie@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168

FROM ${UV_IMAGE} AS uv

# ── deps: every locked dependency, nothing of the project ────────────────────────────────
FROM ${PYTHON_IMAGE} AS deps
# A compiler: llama-cpp-python (the embedder's runtime) ships as an sdist only. git: the
# shelf packages are git sources in uv.lock.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
# CMAKE_ARGS: a portable llama.cpp. A build tuned to the CI runner's CPU dies with SIGILL on
# another host.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.12 \
    CMAKE_ARGS="-DGGML_NATIVE=OFF"
WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-install-project --no-dev

# ── runtime ──────────────────────────────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE}
# git + git-lfs: the vault is a git repository with LFS attachments; openssh-client: the
# clone and sync go over a deploy key; tini: PID 1 that forwards SIGTERM and reaps children
# (jobs, git); libgomp1: llama.cpp's OpenMP runtime.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git git-lfs openssh-client ca-certificates tini libgomp1 \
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
    > /etc/ssh/ssh_known_hosts
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.12 \
    PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1
WORKDIR /app
# The dependency layer: unchanged while uv.lock is. Owned by root: the server reads its code
# and never writes it.
COPY --from=deps /app/.venv /app/.venv
# The project layer: the source, then the project itself into the venv (editable: a .pth to
# /app/src, so this layer is the source and little else). Bytecode for the source only: a
# compile pass over site-packages here would copy every dependency into this layer again.
COPY pyproject.toml uv.lock README.md /app/
COPY src /app/src
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_COMPILE_BYTECODE=0 uv sync --locked --no-dev \
    && python -m compileall -q /app/src

# The image carries the commit it was built from (ADR 0066 decision 7): the same two parts
# `git rev-list` gives in a checkout (src/a2kay/transport/version.py). Last, so a new commit
# rebuilds nothing above.
ARG A2KAY_BUILD_COUNT=""
ARG A2KAY_BUILD_COMMIT=""
ENV A2KAY_BUILD_COUNT=${A2KAY_BUILD_COUNT} \
    A2KAY_BUILD_COMMIT=${A2KAY_BUILD_COMMIT}

# The container's paths, so an operator's `docker exec a2kay a2kay sync` needs no flag.
# The derived indexes live in the config home (<config>/a2kay/<instance>/): dropping that
# volume rebuilds them cold and mints a new agent token. The token gate is on unless
# A2KAY_AUTH=network says otherwise (decision 6).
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
# period do not count, and the probe runs every 5 s there so a ready server is seen at once.
HEALTHCHECK --start-period=15m --start-interval=5s --interval=30s --timeout=10s --retries=3 \
    CMD ["a2kay", "health", "--port", "8000"]
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["a2kay", "serve", "--transport", "http", "--host", "0.0.0.0", "--port", "8000"]
