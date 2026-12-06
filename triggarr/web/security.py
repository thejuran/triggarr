"""Shared web security helpers."""

from __future__ import annotations

from starlette.requests import Request


def is_secure_request(request: Request) -> bool:
    """Return True when the ASGI request scheme is HTTPS.

    Uvicorn/trusted-proxy processing is responsible for translating accepted
    forwarded proto headers into ``request.url.scheme``. Application code must
    not read ``X-Forwarded-Proto`` directly for cookie security decisions.
    """
    return request.url.scheme == "https"


def https_page_seen_as_http(request: Request) -> bool:
    """Return True when the browser sent this request from an ``https://`` page but the app sees plain HTTP.

    That combination means a reverse proxy terminates HTTPS but is not in ``TRUSTED_PROXY_IPS``, so
    cookies set on this response are not marked Secure. Reads only the browser's ``Origin`` header,
    never a forwarded header, and is used for a warning only: it never changes a cookie or a response.
    """
    origin = request.headers.get("origin", "")
    return origin.lower().startswith("https://") and not is_secure_request(request)
