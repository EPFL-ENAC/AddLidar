# Wolfi (glibc, few packages, patched daily), as the other ENAC-IT images.
# Dependabot updates the digest, and the upgrade below takes the current packages.
FROM cgr.dev/chainguard/wolfi-base:latest@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
# GNU versions of tar, du and stat: the script uses options that busybox does not have
RUN echo "$GIT_SHA" > /dev/null && apk upgrade --no-cache && apk add --no-cache \
    bash \
    coreutils \
    curl \
    findutils \
    gawk \
    pigz \
    procps \
    gnutar

# Copy the archive script
COPY archive_one_folder.sh /usr/local/bin/

# Make script executable
RUN chmod +x /usr/local/bin/archive_one_folder.sh

# Set up working directory
WORKDIR /

USER 1000:1000
