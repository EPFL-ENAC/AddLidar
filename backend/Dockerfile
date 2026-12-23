# Both stages use Wolfi (glibc, few packages, patched daily), as the other
# ENAC-IT images. The venv points at the Python of the image, so both stages
# install the same python package. The tag is not pinned: each build takes the
# current base image.
FROM cgr.dev/chainguard/wolfi-base:latest AS builder

RUN apk add --no-cache python-3.14
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

# Never let uv download its own Python
ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/bin/python3.14
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1

WORKDIR /app
COPY lidar-api/pyproject.toml lidar-api/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project

# Final image: no uv, no pip, no build tools
FROM cgr.dev/chainguard/wolfi-base:latest

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
RUN echo "$GIT_SHA" > /dev/null && apk upgrade --no-cache && apk add --no-cache python-3.14

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY lidar-api/ ./

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
ENV PUBLIC_PORT=8000 INTERNAL_PORT=8001
EXPOSE 8000 8001

# The process runs as root, because the files on the mounted volumes
# (database, pod logs, output) belong to root.
CMD ["python", "-m", "src.main"]
