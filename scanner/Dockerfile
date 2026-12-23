# Both stages use Wolfi (glibc, few packages, patched daily), as the other
# ENAC-IT images. Dependabot updates the digest, and the
# upgrade below takes the current packages.
FROM cgr.dev/chainguard/wolfi-base:latest@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS builder

RUN apk add --no-cache python-3.14
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

# Never let uv download its own Python
ENV UV_PYTHON_DOWNLOADS=never UV_PYTHON=/usr/bin/python3.14
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache --no-install-project

# Final image: no uv, no pip, no build tools
FROM cgr.dev/chainguard/wolfi-base:latest@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
# The scanner calls find and du, which busybox provides
RUN echo "$GIT_SHA" > /dev/null && apk upgrade --no-cache && apk add --no-cache python-3.14 bash

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY scanner.py job-batch-compression.template.yaml job-batch-potree-converter.template.yaml ./
COPY lib/ ./lib/

ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

USER 1000:1000

# Command to run the script with the specified arguments
CMD ["python", "scanner.py", "--original-root", "/lidar", "--zip-root", "/zips"]
