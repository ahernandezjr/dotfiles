# syntax=docker/dockerfile:1
#
# Slim Basalt image from the official prebuilt release archive (no CUDA compile).
# Mirrors the upstream Dockerfile's final stage (same CUDA 13 runtime base, cuBLAS,
# python3, uid-1000 basalt user, /data + /models mounts, serve entrypoint) but copies
# the release tree instead of compiling it. See docs/platforms.md#container-image.
#
#   docker build -t basalt:local -f Dockerfile [ --build-arg BASALT_VERSION=v0.11.0 ] .

ARG CUDA_TAG=13.4.3
ARG BASALT_VERSION=v0.11.0
# Self-contained default so the build works with just -f (no --build-args).
ARG BASALT_URL=https://github.com/jesdga95/basalt/releases/download/v0.11.0/basalt-v0.11.0-linux-x64.tar.gz

FROM nvcr.io/nvidia/cuda:${CUDA_TAG}-runtime-ubuntu24.04

# Re-declared in stage scope: an ARG declared before FROM is only available to
# the FROM line itself, so ${BASALT_URL} below would otherwise expand to empty
# and ADD would become a no-op (regardless of --build-arg values).
ARG BASALT_URL=https://github.com/jesdga95/basalt/releases/download/v0.11.0/basalt-v0.11.0-linux-x64.tar.gz

# The base already carries cuBLAS, the one CUDA library the engine loads.
# The FFmpeg libraries are loaded at run time for video input.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates libavcodec60 libavformat60 libavutil58 libswscale7 python3 curl \
    && rm -rf /var/lib/apt/lists/*

# Release archive: bin/, serve/, tools/, data/, docs/, pyproject.toml, uv.lock.
# ADD (not COPY) is intentional: it fetches the release URL at build time.
# (lint hint DL3020 does not apply to URL sources)
ADD ${BASALT_URL} /opt/basalt-release.tar.gz
RUN mkdir -p /opt/basalt \
    && tar xzf /opt/basalt-release.tar.gz -C /opt/basalt --strip-components=1 \
    && rm /opt/basalt-release.tar.gz

WORKDIR /opt/basalt

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Python venv for the server: uv with the versions uv.lock pins, system python3.
RUN --mount=type=cache,target=/root/.cache/uv \
    curl -LsSf https://astral.sh/uv/install.sh | sh \
    && UV_PYTHON=/usr/bin/python3 UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never \
       /root/.local/bin/uv sync --directory /opt/basalt \
    && python3 -m compileall -q -j 0 --invalidation-mode unchecked-hash \
        /opt/basalt/serve /opt/basalt/tools /opt/basalt/.venv/lib

# The ubuntu base's own uid 1000 user gives way to basalt, which owns /data and
# nothing else: the tree under /opt/basalt stays root's.
RUN if getent passwd ubuntu >/dev/null; then userdel ubuntu && rm -rf /home/ubuntu; fi \
    && if getent group ubuntu >/dev/null; then groupdel ubuntu; fi \
    && groupadd --gid 1000 basalt \
    && useradd --uid 1000 --gid basalt --home-dir /data --no-create-home --shell /usr/sbin/nologin basalt \
    && mkdir -p /data /models \
    && chown basalt:basalt /data

ENV HOME=/data \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/basalt/bin:$PATH

USER 1000:1000

# Check the same import the server needs before it starts.
RUN .venv/bin/python -c "import serve.doctor"

EXPOSE 8080

# Arguments given after the image name follow the entrypoint, e.g. --api-key KEY.
ENTRYPOINT ["basalt", "serve", "--config", "/data/basalt_config.json", "--host", "0.0.0.0"]
