# ---- Stage 1: Tailwind CSS builder ----
# Compiles Tailwind CSS using pytailwindcss. Only the output.css artifact
# is carried forward to the production image.
FROM python:3.13-slim AS builder

# Pin the Tailwind binary version downloaded by pytailwindcss.
# Bump this when upgrading Tailwind CSS (must match the version used
# during local development with `tailwindcss -w`).
ENV TAILWINDCSS_VERSION=v4.2.2

WORKDIR /build

COPY pyproject.toml .
COPY triggarr/ triggarr/

RUN pip install --no-cache-dir pytailwindcss \
    && tailwindcss_install \
    && tailwindcss -i triggarr/static/css/input.css -o triggarr/static/css/output.css --minify


# ---- Stage 2: Locked dependency export ----
# Build-only stage: pins uv to export pyproject.toml's resolved, hash-pinned
# dependency set from uv.lock. Neither uv nor this stage ships in the final
# image -- only the exported requirements-locked.txt file is copied out.
FROM python:3.13-slim AS deps

ENV UV_VERSION=0.12.17

WORKDIR /build

COPY pyproject.toml uv.lock ./

RUN pip install --no-cache-dir "uv==${UV_VERSION}" \
    && uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file requirements-locked.txt


# ---- Stage 3: Production image ----
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Security upgrades the python:3.13-slim base image does not ship yet:
#   zlib1g   (CVE-2026-76844, CVE-2026-85091) >= 1:1.3.dfsg+really1.3.1-1+deb13u1
#   libzstd1 (CVE-2026-124851)                >= 1.5.7+dfsg-1+deb13u1
#   libssl3t64, openssl, openssl-provider-legacy
#            (CVE-2026-107494, CVE-2026-124709) >= 3.5.10-1~deb13u1
#   libc6, libc-bin (CVE-2026-136270)       >= 2.41-12+deb13u6
# The os-scan gate blocks HIGH findings that have a fix (docs/os-scan-policy.md).
# The version checks fail the build if a fixed package was not installed
# (--only-upgrade exits 0 when the mirror has nothing newer), so the image
# never silently keeps a vulnerable library. Once the base image carries a
# package's fixed version, remove that package from the install list AND its
# dpkg --compare-versions line; when no package is left, remove the whole step.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade zlib1g libzstd1 \
        libssl3t64 openssl openssl-provider-legacy libc6 libc-bin \
    && rm -rf /var/lib/apt/lists/* \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' zlib1g)" ge "1:1.3.dfsg+really1.3.1-1+deb13u1" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge "1.5.7+dfsg-1+deb13u1" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libssl3t64)" ge "3.5.10-1~deb13u1" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' openssl)" ge "3.5.10-1~deb13u1" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' openssl-provider-legacy)" ge "3.5.10-1~deb13u1" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc6)" ge "2.41-12+deb13u6" \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc-bin)" ge "2.41-12+deb13u6"

# Install exactly the locked, hash-checked dependency set -- never
# pyproject.toml's loose constraints -- so the image can't silently
# diverge from the lockfile CI already audited (CIMAINT-01).
COPY --from=deps /build/requirements-locked.txt /tmp/requirements-locked.txt
RUN pip install --no-cache-dir --require-hashes --no-deps -r /tmp/requirements-locked.txt \
    && rm /tmp/requirements-locked.txt

COPY pyproject.toml .
COPY triggarr/ triggarr/
COPY CHANGELOG.md .
RUN pip install --no-cache-dir --no-deps .

# Pull compiled CSS from the builder stage
COPY --from=builder /build/triggarr/static/css/output.css triggarr/static/css/output.css

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Create a non-root fallback user for security scanners and in case
# entrypoint.sh fails before its own setpriv privilege drop.
RUN useradd -r -s /sbin/nologin -d /config triggarr_default

EXPOSE 8484

VOLUME /config

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8484/health')" || exit 1

ENTRYPOINT ["/entrypoint.sh"]
