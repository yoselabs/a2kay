# The test image: the whole gate (`just check`), the suite, and mutation runs (`just prune`) in a
# Linux container. On the macOS host every process and file is scanned, which makes the suite and
# mutmut 12-17x slower (docs/research/test-pruning-method.md §1).
#
# Build context = the repo; ignore file = test.Dockerfile.dockerignore (the shipped .dockerignore
# drops tests/). The shelf clone is a second, named context (`--build-context shelf=<clone>`):
# `just guard` and `just preset` read its tools/ and its pyproject. A third, `head`, holds the
# committed pyproject.toml (`just test-image` writes it).
#
# Code is copied into the image filesystem, never bind-mounted: a bind mount brings the slow path back.

FROM python:3.12-slim@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 AS base
RUN apt-get update && apt-get install -y --no-install-recommends git git-lfs media-types time procps \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/venv \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_NO_SYNC=1 \
    UV_FROZEN=1 \
    PATH=/opt/venv/bin:$PATH \
    HF_HUB_OFFLINE=1 \
    SHELF_HOME=/shelf

# The requirements, derived from the lock alone. A pyproject edit that leaves them unchanged keeps
# the dependency layer below cached. CUDA wheels, triton and llama.cpp are dropped: no test outside
# the `model` mark needs them (the suite stubs the embedder and the reranker); llama.cpp is built
# for CPU in a layer of its own, for the `model` tests `just check` runs. Shelf packages on a
# local path are installed further down, from the shelf context. Torch comes CPU-only,
# at the version the lock pins. mutmut asks for click>=8.4.2; it is installed without letting it move
# the lock's click.
FROM base AS req
# The export below pipes; a failing grep must fail the build, not be masked by the next command.
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
WORKDIR /req
COPY pyproject.toml uv.lock README.md ./
RUN uv export --frozen --no-emit-project --no-hashes --all-groups -o req.txt \
 && grep -v -E '^(nvidia-|triton|torch==|llama-cpp-python|-e )' req.txt > req2.txt \
 && { grep -E '^-e .*shelf/packages/' req.txt | sed -E 's#^-e .*shelf/packages/#/shelf/packages/#' || true; } > local.txt \
 && grep -E '^torch==' req.txt | cut -d' ' -f1 > torch.txt \
 && grep -E '^llama-cpp-python==' req.txt | cut -d' ' -f1 > llama.txt

FROM base
# The tree's uv sources may name local shelf paths that do not exist here; the venv is built above.
ENV UV_NO_SOURCES=1
COPY --from=req /req/req2.txt /req/torch.txt /req/llama.txt /req/local.txt /tmp/
RUN uv venv /opt/venv --python /usr/local/bin/python3.12 \
    && uv pip install --no-deps -r /tmp/req2.txt \
    && uv pip install --no-deps -r /tmp/torch.txt --index-url https://download.pytorch.org/whl/cpu \
    && uv pip install -c /tmp/req2.txt "libcst>=1.9" "setproctitle>=1.3.7" "textual>=1" \
    && uv pip install --no-deps mutmut==3.8.0
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake \
    && CMAKE_ARGS="-DGGML_NATIVE=OFF" uv pip install --no-deps -r /tmp/llama.txt \
    && rm -rf /var/lib/apt/lists/*
RUN git config --global user.name "a2kay test" && git config --global user.email "test@example.invalid" \
    && git config --global init.defaultBranch main && git config --global --add safe.directory '*'
COPY --from=shelf pyproject.toml justfile /shelf/
COPY --from=shelf tools /shelf/tools
# Shelf packages the tree takes from a local path while they are co-developed (an uncommitted
# path source): installed from the shelf clone. Empty when every source is a git tag.
COPY --from=shelf packages /shelf/packages
RUN if [ -s /tmp/local.txt ]; then uv pip install --no-deps -r /tmp/local.txt; fi
WORKDIR /app
COPY . /app/
# A repository of its own, so `just guard` (which reads HEAD) and the version tests have one. HEAD is
# the tree as copied, except pyproject.toml, which is the host repo's committed one (the `head`
# context): the guard asks what is committed, and the working copy may carry a local shelf path.
COPY --from=head pyproject.toml /tmp/head-pyproject.toml
RUN uv pip install --no-deps -e /app \
    && git init -q && cp pyproject.toml /tmp/wt-pyproject.toml && cp /tmp/head-pyproject.toml pyproject.toml \
    && git add -A && git commit -qm "test image" --no-verify && cp /tmp/wt-pyproject.toml pyproject.toml
