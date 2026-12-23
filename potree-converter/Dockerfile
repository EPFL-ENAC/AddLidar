# Download stage
FROM ubuntu:24.10@sha256:cdf755952ed117f6126ff4e65810bf93767d4c38f5c7185b50ec1f1078b464cc AS downloader

# Install tools needed for downloading
RUN apt-get update && apt-get install -y \
    curl \
    jq \
    wget \
    unzip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /download

# Download PotreeConverter
# Pin to specific version to avoid API rate limits
RUN VERSION="2.1.2" && \
    REPO="potree/PotreeConverter" && \
    DOWNLOAD_URL="https://github.com/$REPO/releases/download/$VERSION/PotreeConverter_${VERSION}_x64_linux.zip" && \
    echo "Downloading PotreeConverter $VERSION from: $DOWNLOAD_URL" && \
    wget -v --tries=3 --timeout=30 "$DOWNLOAD_URL" && \
    echo "Download complete, unzipping..." && \
    unzip "PotreeConverter_${VERSION}_x64_linux.zip" && \
    mv "PotreeConverter_${VERSION}_x64_linux" PotreeConverter && \
    rm -rf PotreeConverter/resources && \
    chmod +x PotreeConverter/PotreeConverter

# Runtime stage
FROM ubuntu:24.10@sha256:cdf755952ed117f6126ff4e65810bf93767d4c38f5c7185b50ec1f1078b464cc

# The value changes on each commit, so the upgrade never comes from the cache
ARG GIT_SHA=local
# PotreeConverter 2.1.2 needs glibc 2.38 and libtbb12, so Ubuntu 24.04 or later. The job calls curl.
RUN echo "$GIT_SHA" > /dev/null && apt-get update && apt-get upgrade -y && \
    apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    libstdc++6 \
    libtbb12 && \
    rm -rf /var/lib/apt/lists/*

# Create app directory
WORKDIR /app

# Copy PotreeConverter from downloader stage
COPY --from=downloader /download/PotreeConverter /app/
COPY entrypoint.sh /entrypoint.sh

# Set permissions
RUN chmod +x /app/PotreeConverter /entrypoint.sh

USER 1000:1000

ENTRYPOINT ["/entrypoint.sh"]
CMD ["--help"]
