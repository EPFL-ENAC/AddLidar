# Wolfi (glibc, few packages, patched daily), as the other ENAC-IT images.
# The tag is not pinned: each build takes the current base image.
FROM cgr.dev/chainguard/wolfi-base:latest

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
