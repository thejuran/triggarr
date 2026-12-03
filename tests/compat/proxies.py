"""The reverse-proxy images and example configuration files the compatibility matrix uses.

Every image is pinned by digest, so a moved tag cannot change what the matrix tests. The example
files are the shipped ones in ``docs/reverse-proxy``; the matrix loads exactly those.

This module imports nothing from Playwright or ``triggarr`` so ordinary tests and the CI job can use it.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "docs" / "reverse-proxy"

# Example files reference /certs/fullchain.pem and /certs/privkey.pem.
CERT_MOUNT = "/certs"
# Every proxy row listens on 443 inside its container; Docker assigns the host port.
HTTPS_PORT = 443
# Example files proxy to triggarr:8484.
UPSTREAM_ALIAS = "triggarr"
SUBPATH_PREFIX = "/triggarr"


@dataclass(frozen=True)
class ProxyImage:
    """A proxy image pinned by digest, with the version that digest was observed to run."""

    name: str
    ref: str
    version: str
    source_tag: str


# Digests are the multi-arch index digests of the tags below, resolved 2026-12-02.
NGINX = ProxyImage(
    name="nginx",
    ref="nginx@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae",
    version="1.31.10",
    source_tag="nginx:1-alpine",
)
TRAEFIK = ProxyImage(
    name="traefik",
    ref="traefik@sha256:00c9734983e74ae35a1fc18eaee9e9da13f3dde95c4e45b3b8c3b60e0dbd2d17",
    version="3.8.0",
    source_tag="traefik:v3",
)
CADDY = ProxyImage(
    name="caddy",
    ref="caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0",
    version="2.11.9",
    source_tag="caddy:2-alpine",
)

ALL_IMAGES: tuple[ProxyImage, ...] = (NGINX, TRAEFIK, CADDY)


@dataclass(frozen=True)
class RowLayout:
    """Which image a row runs, which example files it loads (file name, path in the container) and its prefix."""

    image: ProxyImage
    files: tuple[tuple[str, str], ...]
    prefix: str = ""


_NGINX_CONF = "/etc/nginx/conf.d/default.conf"
_TRAEFIK_STATIC = "/etc/traefik/traefik.yml"
_TRAEFIK_DYNAMIC = "/etc/traefik/dynamic.yml"
_CADDYFILE = "/etc/caddy/Caddyfile"

ROW_LAYOUT: dict[str, RowLayout] = {
    "nginx": RowLayout(NGINX, (("nginx.conf", _NGINX_CONF),)),
    "nginx-host-rewrite": RowLayout(NGINX, (("nginx-host-rewrite.conf", _NGINX_CONF),)),
    "swag-style": RowLayout(NGINX, (("swag-style.conf", _NGINX_CONF),)),
    "swag-style-custom-port": RowLayout(NGINX, (("swag-style-custom-port.conf", _NGINX_CONF),)),
    "traefik": RowLayout(
        TRAEFIK, (("traefik-static.yml", _TRAEFIK_STATIC), ("traefik-dynamic.yml", _TRAEFIK_DYNAMIC))
    ),
    "caddy": RowLayout(CADDY, (("Caddyfile", _CADDYFILE),)),
    "subpath-nginx": RowLayout(NGINX, (("subpath-nginx.conf", _NGINX_CONF),), SUBPATH_PREFIX),
    "subpath-traefik": RowLayout(
        TRAEFIK,
        (("traefik-static.yml", _TRAEFIK_STATIC), ("subpath-traefik-dynamic.yml", _TRAEFIK_DYNAMIC)),
        SUBPATH_PREFIX,
    ),
    "subpath-caddy": RowLayout(CADDY, (("subpath-Caddyfile", _CADDYFILE),), SUBPATH_PREFIX),
}

ROWS: tuple[str, ...] = ("direct", *ROW_LAYOUT)


def main(argv: list[str]) -> int:
    """``--refs`` prints one image reference per line (the CI job pre-pulls from this list)."""
    if argv != ["--refs"]:
        sys.stderr.write("usage: python -m tests.compat.proxies --refs\n")
        return 2
    for image in ALL_IMAGES:
        sys.stdout.write(f"{image.ref}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
