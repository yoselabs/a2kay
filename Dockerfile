# a2kay — self-contained offline image (ADR 0023 / a2kay-container).
#
# Serves the a2kay surfaces over HTTP. With a2kit 0.44 `serve --transport http`
# multiplexes the MCP surface under /mcp and the REST API under /api (narrow with
# --select 'surface=mcp'). Every ML/extension asset (embedding model, docling
# models; sqlite-vec ships in its wheel and is load-checked) is BAKED at build so
# the runtime container needs no network. Multi-stage: a heavy builder bakes deps + assets, a lean runtime
# copies the venv and the asset caches.
#
# The internal spoke (first-party jobs over a 0600 UDS, ADR-0029) IS enabled here:
# the CMD passes `--internal-uds`, so the on-serve scheduler runs the bundled jobs
# (reactive + scheduled) out of the box. Job *execution* stays gated by vault trust
# — a fresh/untrusted vault runs the scheduler but executes nothing until
# `a2kay admin trust_vault` grants trust (hash-pinned). Drop the flag from the CMD
# to run without the spoke (no jobs).
#
#   docker build -t a2kay .
#   docker run --rm -p 8000:8000 \
#       -v /path/to/vault:/vault \
#       -v a2kay-derived:/derived \
#       -e A2KIT_CONFIG_HOME=/derived a2kay
#
# Then warm the index once:  docker exec <id> a2kay admin reindex

# The base image, pinned by digest (dependabot bumps it; tools/check_dockerfile_pins.py checks it).
ARG PYTHON_IMAGE=python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
# CPU-only torch: a2kay forces CPU accelerators and the GPU wheel is multi-GB.
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu

# Cache locations (HF_HOME / HOME) are set per-stage below and kept identical so
# the baked caches copy cleanly from builder to runtime.

# ---- builder: install deps + bake assets -----------------------------------
FROM ${PYTHON_IMAGE} AS builder
ARG TORCH_INDEX_URL
ENV HF_HOME=/opt/cache/hf \
    HOME=/opt/cache/home \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_TORCH_BACKEND=cpu \
    PIP_INDEX_URL=https://pypi.org/simple

COPY --from=ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168 /uv /usr/local/bin/uv

# llama-cpp-python (the GGUF embedder) builds llama.cpp from source: a compiler and cmake. uv fetches the shelf
# packages (git sources in uv.lock) with git, which the slim image lacks.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
# Install the project + deps into /opt/venv (CPU torch via the extra index).
RUN uv sync --frozen --no-dev --extra-index-url "${TORCH_INDEX_URL}"

COPY scripts ./scripts
# Bake the embedding model (embeddinggemma GGUF), the reranker and docling models; check sqlite-vec loads.
RUN mkdir -p "${HF_HOME}" "${HOME}" && /opt/venv/bin/python scripts/prefetch_assets.py

# ---- runtime: lean, offline -------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime
ENV HF_HOME=/opt/cache/hf \
    HOME=/opt/cache/home \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    PATH=/opt/venv/bin:$PATH \
    A2KIT_CONFIG_HOME=/derived

# llama.cpp's CPU backend links OpenMP.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /opt/cache /opt/cache
COPY --from=builder /app/src /app/src

# Optional build-time guard: assets must load offline or the build fails.
COPY scripts /app/scripts
RUN HF_HUB_OFFLINE=1 /opt/venv/bin/python /app/scripts/offline_smoke.py

# The vault is mounted here; build_app() uses the working directory as the vault.
WORKDIR /vault
VOLUME ["/vault", "/derived"]
EXPOSE 8000
# `--internal-uds` enables the on-serve job runtime; `/tmp` is container-local +
# writable and outside the vault (the socket is never indexed). Execution is still
# trust-gated (see the comment near the top).
CMD ["a2kay", "serve", "--transport", "http", "--host", "0.0.0.0", "--port", "8000", "--internal-uds", "/tmp/a2kay-spoke.sock"]
