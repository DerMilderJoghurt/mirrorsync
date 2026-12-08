# Take the rclone binary from the official image
FROM rclone/rclone:1.76 AS rclone

FROM python:3.15-alpine
# Time zone data comes via pip (tzdata). Bring Alpine packages (e.g. openssl, busybox) up to date during the build:
# the Python base image is rebuilt less often than Alpine ships security fixes (since 1.60.8).
# ARG VERSION comes first so the build cache runs this step again for every new version.
ARG VERSION=1.62.0
RUN apk upgrade --no-cache
# rsync (transfer over SSH) and restic (backup with versions) since 1.61.0; sshpass for SSH password login
RUN apk add --no-cache rsync openssh-client sshpass restic
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone

WORKDIR /app
COPY app/requirements.txt .
# Robust against slow or flaky connections to PyPI: longer timeout, more retries
# and up to 3 complete attempts with a pause in between.
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_DEFAULT_TIMEOUT=60 PIP_RETRIES=10
RUN for i in 1 2 3; do \
      pip install --no-cache-dir -r requirements.txt && exit 0; \
      echo "pip install failed (attempt $i of 3), retrying in 15 seconds ..."; sleep 15; \
    done; \
    echo "ERROR: Python packages could not be downloaded from PyPI. Check the Docker host's internet connection/DNS."; \
    exit 1
# pip/setuptools are only needed for the build. They bundle their own older copies of urllib3 and msgpack that
# vulnerability scanners report, so they are removed from the final image (MirrorSync does not need them at runtime).
RUN pip uninstall -y pip setuptools wheel >/dev/null 2>&1; \
    rm -rf /usr/local/lib/python3*/ensurepip /usr/local/lib/python3*/site-packages/setuptools* \
           /usr/local/lib/python3*/site-packages/pip* /usr/local/bin/pip*
COPY app/ .
# Release notes for the /changelog page and "New in this version"
COPY CHANGELOG*.md ./

LABEL org.opencontainers.image.title="MirrorSync" org.opencontainers.image.version=$VERSION
ENV TZ=Europe/Berlin CONFIG_DIR=/config LOG_DIR=/logs PORT=8080 PYTHONUNBUFFERED=1
VOLUME ["/config", "/logs"]
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s CMD wget -qO- "http://127.0.0.1:${PORT}/health" || exit 1
CMD ["python", "app.py"]
