"""Security middleware for Triggarr web server."""

from __future__ import annotations

import base64
import secrets
import time
from urllib.parse import quote, urlsplit

from fastapi import FastAPI
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import get_route_path

from triggarr.auth import COOKIE_MAX_AGE, sign_session, validate_session, verify_password_async
from triggarr.models.config import AuthConfig
from triggarr.web import credential_basis
from triggarr.web.credential_basis import same_basic_credentials
from triggarr.web.disconnect import watch_client_disconnect
from triggarr.web.rate_limit import (
    basic_auth_limiter,
    basic_lockout_warnings,
    credentials_changed_warnings,
    cross_site_warnings,
    untrusted_proxy_warnings,
)
from triggarr.web.security import is_secure_request

# Paths that bypass authentication entirely. Each entry exempts exactly that path and anything that
# continues with "/" after it: /static covers all static assets, /login covers GET and POST, /setup
# covers the setup flow, /reset covers the password-reset pages. A look-alike such as /loginx or
# /healthz is not exempt (BNDRY-04).
EXEMPT_PREFIXES = ("/health", "/static", "/login", "/setup", "/reset")


def is_exempt_path(route_path: str) -> bool:
    """True when the route path equals an exempt entry or continues with "/" after one."""
    return any(route_path == p or route_path.startswith(p + "/") for p in EXEMPT_PREFIXES)


# Largest request body a Basic request may carry. The whole body is buffered before the password is
# verified, so a client disconnect can be observed and the credentials re-checked after the body is in.
_BASIC_WATCH_MAX_BODY = 65536


def _basic_body_is_bounded(request: Request) -> bool:
    """True when the body is absent, or small and not chunked, so it can be read before the password check.

    A Basic request whose body fails this test is refused with 413 (CR-01).
    """
    if "transfer-encoding" in request.headers:
        return False
    length = request.headers.get("content-length")
    if length is None:
        return True
    try:
        value = int(length)
    except ValueError:
        return False
    return 0 <= value <= _BASIC_WATCH_MAX_BODY


def _response_sets_session_cookie(response: Response) -> bool:
    """True when the response already carries a Set-Cookie for ``triggarr_session``."""
    return any(
        value.split(b"=", 1)[0].strip() == b"triggarr_session"
        for name, value in response.raw_headers
        if name.lower() == b"set-cookie"
    )


def _has_control_chars(s: str) -> bool:
    """SEC-03 D-09: Return True if string contains any C0 control char (0x00..0x1F) or DEL (0x7F)."""
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in s)


def apply_security_headers(response: Response, nonce: str) -> None:
    """Set the framing, sniffing, referrer and content-security headers on a response."""
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    # SEC-01 D-04: script-src uses per-request nonce; style-src keeps 'unsafe-inline' for Tailwind utility output
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add standard security response headers to every response.

    Sets X-Frame-Options (clickjacking), X-Content-Type-Options (MIME sniffing),
    and Referrer-Policy headers.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Add security headers to the response.

        Generates a per-request CSP nonce BEFORE call_next so the template render
        can read it via the csp_nonce context_processor (see routes.py).
        """
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        apply_security_headers(response, nonce)
        return response


async def _internal_error_response(request: Request, exc: Exception) -> Response:
    """Plain 500 with the security headers and no error text; the server logs the error itself."""
    response = PlainTextResponse("Internal Server Error", status_code=500)
    apply_security_headers(response, secrets.token_urlsafe(16))
    return response


def install_security_middleware(app: FastAPI) -> None:
    """Add the three security layers in the one order production and tests share.

    ``add_middleware`` puts each new layer outside the ones added before it, so the layers are added
    as cross-site check, then auth, then security headers. On a request they run headers first, then
    auth, then the cross-site check. The headers layer is outermost so that redirects, 401, 403 and
    429 responses produced by the inner layers also carry the headers, while auth still runs before
    the cross-site check. A handler for unhandled errors gives 500 responses the same headers.
    """
    app.add_middleware(OriginCheckMiddleware)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_exception_handler(Exception, _internal_error_response)


_DEFAULT_PORTS = {"http": 80, "https": 443}


def _same_origin(source: str, host_header: str) -> bool:
    """True when an Origin or Referer value names the same host and port as the Host header.

    Hosts are compared case-insensitively and an omitted port means the default for the source's
    scheme (80 for http, 443 for https). The scheme itself is deliberately not compared: that is an
    owner-approved deviation from the "scheme, host and port" wording of BNDRY-03 (OD-1 in
    94-OWNER-DECISIONS.md, recorded in 94-VERDICTS.md). A TLS-terminating proxy that is not in the
    trusted list makes the app see http, so comparing the scheme would refuse every form post from
    those deployments. Origin `null`, userinfo, a missing or malformed host and an unparsable port
    all return False. Only the two arguments are read; no forwarded header is consulted.
    """
    try:
        src = urlsplit(source)
        scheme = src.scheme
        if scheme not in _DEFAULT_PORTS or not src.hostname or src.username is not None or src.password is not None:
            return False
        src_port = _DEFAULT_PORTS[scheme] if src.port is None else src.port

        if not host_header:
            return False
        host = urlsplit("//" + host_header)
        if not host.hostname or host.username is not None or host.password is not None:
            return False
        if host.path or host.query or host.fragment:
            return False
        host_port = _DEFAULT_PORTS[scheme] if host.port is None else host.port
    except ValueError:
        return False
    return src.hostname == host.hostname and src_port == host_port


class OriginCheckMiddleware(BaseHTTPMiddleware):
    """Reject cross-site state-changing requests by fetch metadata, Origin and Referer.

    For POST/PUT/PATCH/DELETE requests:

    1. ``Sec-Fetch-Site: cross-site`` is refused with 403 whatever Origin or Referer say, and even
       when both are absent. Browsers set this header and page script cannot. Any other value,
       including an unknown one, falls through to step 2.
    2. The Origin header (or Referer as fallback) must name the same host and port as the Host
       header, compared after normalizing case and default ports (see ``_same_origin``).

    A request carrying none of Sec-Fetch-Site, Origin and Referer is allowed: API-key, Basic and
    curl clients send none of them. That is a known limitation, not proof of safety. Browsers send
    Sec-Fetch-Site only to https and localhost origins, so on a plain-HTTP LAN deployment the
    Origin check is the only browser defence. GET/HEAD/OPTIONS always pass through.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Check fetch metadata and Origin/Referer on mutating requests, pass through otherwise."""
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
                return self._forbidden(request, "sec_fetch_site")

            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            host = request.headers.get("host", "")

            if origin:
                if not _same_origin(origin, host):
                    return self._forbidden(request, "origin")
            elif referer and not _same_origin(referer, host):
                return self._forbidden(request, "origin")
            # No Origin or Referer: allowed, so header-less clients keep working

        return await call_next(request)

    @staticmethod
    def _forbidden(request: Request, rule: str) -> Response:
        """Return the 403, with one rate-limited warning that carries only the rule and peer address."""
        client_ip = request.client.host if request.client else "unknown"
        if cross_site_warnings.should_log(client_ip):
            logger.warning("cross_site_request_blocked rule={rule} client_ip={ip}", rule=rule, ip=client_ip)
        return Response("Forbidden", status_code=403)


def _forwarded_host(entry: str) -> str:
    """The host of one ``X-Forwarded-For`` entry, normalized the way uvicorn does before it uses it.

    uvicorn strips the brackets of an IPv6 address and an optional port (``[2001:db8::1]:443``,
    ``203.0.113.7:54321``) before it sets the client address, so the comparison below must use the
    same host. Anything else is returned stripped and otherwise unchanged.
    """
    value = entry.strip()
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            return value
        rest = value[end + 1 :]
        return value[1:end] if not rest or rest.startswith(":") else value
    if value.count(":") == 1:
        host, _, port = value.partition(":")
        return host if port.isdigit() else value
    return value


def _warn_untrusted_forwarder(request: Request) -> None:
    """Log one throttled warning when forwarded headers arrive from a peer that is not trusted.

    Owner decision OD-2 (2026-12-01, 94-OWNER-DECISIONS.md) allows application code to read
    ``X-Forwarded-For`` for this one purpose and no other: detection only. The value is used for a
    single membership comparison. It is never logged, stored, used to choose the client address,
    used for rate limiting, or used to allow or deny a request, and this function never raises and
    never changes the response.

    uvicorn replaces the client address with an entry of the header only when the peer is in the
    trusted list. If the client address is not among the header's entries, the header was ignored,
    so every user behind that peer shares one sign-in limit. Blind spot: a proxy that lists its own
    address in the header looks trusted here. No other forwarded header is read.
    """
    try:
        # uvicorn joins every X-Forwarded-For line before it picks the client, so read them all (a proxy
        # such as HAProxy adds its own line rather than appending to the client's).
        value = ",".join(request.headers.getlist("x-forwarded-for"))
        if not value:
            return
        client_ip = request.client.host if request.client else "unknown"
        if client_ip in {_forwarded_host(entry) for entry in value.split(",")}:
            return
        if untrusted_proxy_warnings.should_log(client_ip):
            logger.warning(
                "untrusted_proxy_forwarded_headers peer={ip} -- forwarded headers from this address are "
                "ignored because it is not in TRUSTED_PROXY_IPS. Add it to TRUSTED_PROXY_IPS only if it is your "
                "own reverse proxy (until then all clients behind it share one sign-in limit). If it is not, a "
                "client is sending forwarded headers directly and nothing should change",
                ip=client_ip,
            )
    except Exception:  # noqa: BLE001 - detection must never affect a request
        logger.opt(exception=False).debug("untrusted_proxy_check_failed")


class AuthMiddleware(BaseHTTPMiddleware):
    """Deny-all authentication middleware with path whitelist.

    Every non-exempt request must pass one of the authentication checks
    defined in the dispatch method. Check order follows D-10 from the
    phase context:
      1. needs_setup -> redirect to /setup
      2. is_disabled -> pass through
      3. method == External -> pass through
      4. valid session cookie -> pass through
      5. valid X-Api-Key -> pass through
      6. method == Basic -> check Authorization header
      7. fallback -> redirect to /login (browser) or 401 JSON (API)
    """

    _disabled_warned_at: float = 0.0
    _DISABLED_WARN_INTERVAL: float = 60.0  # seconds

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Gate every non-exempt route through authentication checks."""
        _warn_untrusted_forwarder(request)
        # The route path has the deployment sub-path (root_path) removed, the same way Starlette's
        # router sees it, so exempt matching works behind a prefix-stripping proxy.
        path = get_route_path(request.scope)
        root_path = request.scope.get("root_path", "").rstrip("/")

        # Exempt paths pass through without auth (exact match or continuing with "/").
        if is_exempt_path(path):
            return await call_next(request)

        auth = request.app.state.settings.auth

        # Step 1: needs_setup -> redirect to /setup
        if auth.needs_setup:
            if self._is_browser(request):
                return RedirectResponse(f"{root_path}/setup", status_code=302)
            return JSONResponse({"detail": "Setup required", "setup_url": f"{root_path}/setup"}, status_code=401)

        # Step 2: Disabled -> pass through + warning
        if auth.is_disabled:
            now = time.monotonic()
            if now - AuthMiddleware._disabled_warned_at >= AuthMiddleware._DISABLED_WARN_INTERVAL:
                logger.warning(
                    "Authentication is disabled -- all requests are unauthenticated. "
                    "Set auth.method in triggarr.toml to enable."
                )
                AuthMiddleware._disabled_warned_at = now
            credential_basis.record(request, "disabled", auth)
            return await call_next(request)

        # Step 3: External -> pass through
        if auth.method == "External":
            credential_basis.record(request, "external", auth)
            return await call_next(request)

        # Step 4: Valid session cookie -> pass through
        cookie = request.cookies.get("triggarr_session")
        username = validate_session(cookie, auth.session_secret.get_secret_value())
        if username:
            credential_basis.record(request, "session", auth)
            return await call_next(request)

        # Step 5: Valid X-Api-Key -> pass through (timing-safe comparison)
        api_key = request.headers.get("x-api-key")
        stored_key = auth.api_key.get_secret_value()
        if api_key and stored_key and secrets.compare_digest(api_key, stored_key):
            credential_basis.record(request, "api_key", auth)
            return await call_next(request)

        # Step 6: Basic auth mode -> check Authorization header
        if auth.method == "Basic":
            return await self._handle_basic_auth(request, auth, call_next)

        # Step 7: Fallback -> redirect or 401
        if self._is_browser(request):
            next_url = quote(root_path + path, safe="/")
            return RedirectResponse(f"{root_path}/login?next={next_url}", status_code=302)
        return JSONResponse({"detail": "Authentication required"}, status_code=401)

    @staticmethod
    def _is_browser(request: Request) -> bool:
        """Check if the request comes from a browser based on Accept header."""
        accept = request.headers.get("accept", "")
        return "text/html" in accept

    @staticmethod
    async def _handle_basic_auth(
        request: Request, auth: AuthConfig, call_next: RequestResponseEndpoint
    ) -> Response:
        """Decode Basic auth header, verify credentials, set session cookie on success.

        Each Basic attempt takes one unit of the failed-attempt allowance on arrival, before the
        password check, so simultaneous guesses cannot all pass the check first (RLIM-02). Only a
        verified success whose client is still there gives its own unit back.
        """
        authorization = request.headers.get("authorization", "")
        client_ip = request.client.host if request.client else "unknown"
        challenge = Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Triggarr"'})
        if not authorization.startswith("Basic "):
            return challenge

        # CR-01 (owner decision 2026-12-01, supersedes the OD-4 pass-through for Basic): a chunked body,
        # or one over the cap, could only be read by the handler after the credentials were re-checked,
        # so a client could hold it open across a password change. Refuse it here, before the attempt
        # limiter and the password check: the answer does not depend on the credentials, so it reveals
        # nothing and costs no unit, runs no password check, refunds nothing and sets no cookie.
        if not _basic_body_is_bounded(request):
            return PlainTextResponse("Request body too large or chunked for Basic authentication", status_code=413)

        reservation, retry_after = basic_auth_limiter.reserve(client_ip)
        if reservation is None:
            if basic_lockout_warnings.should_log(client_ip):
                logger.warning("basic_auth_locked_out client_ip={ip}", ip=client_ip)
            return Response(
                "Too many failed sign-in attempts",
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )

        try:
            decoded = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            logger.warning(
                "basic_auth_rejected reason={reason} client_ip={ip}",
                reason="decode_failure",
                ip=client_ip,
            )
            return challenge
        username, _, password = decoded.partition(":")
        if _has_control_chars(username) or _has_control_chars(password):
            logger.warning(
                "basic_auth_rejected reason={reason} client_ip={ip}",
                reason="control_char",
                ip=client_ip,
            )
            return challenge

        # compare_digest raises TypeError for non-ASCII str arguments, so compare bytes (R9). A wrong
        # username never reads the body or runs a password check, and keeps its unit (D-02).
        if not secrets.compare_digest(username.encode(), auth.username.encode()):
            return challenge

        # The body is bounded (checked above), so it is read in full before the password check.
        try:
            await request.body()
        except ClientDisconnect:
            logger.info("Basic sign-in result not delivered: client disconnected; the attempt stays counted")
            return Response(status_code=400)
        # The body is now cached and replayed to the handler, so the only message receive() can
        # still deliver is the disconnect.
        async with watch_client_disconnect(request.receive) as watch:
            credentials_ok = await verify_password_async(password, auth.password_hash.get_secret_value())
            client_gone = watch.client_gone()

        if not credentials_ok:
            return challenge
        if client_gone:
            logger.info("Basic sign-in result not delivered: client disconnected; the attempt stays counted")
            return Response(status_code=400)

        # The owner may have replaced the credentials while this request waited for its body or the
        # password check. Re-read the live config: a password that is no longer current is a failed
        # attempt (no handler, no cookie, unit kept), answered exactly like a wrong password (F001).
        current = request.app.state.settings.auth
        if not same_basic_credentials(auth, current):
            # Fixed text and the peer address only: never the username, header value or hashes (IN-02).
            if credentials_changed_warnings.should_log(client_ip):
                logger.warning(
                    "basic_auth_rejected reason={reason} client_ip={ip}", reason="credentials_changed", ip=client_ip
                )
            return challenge

        basic_auth_limiter.release(reservation)
        credential_basis.record(request, "basic", auth)
        response = await call_next(request)
        # The handler may itself have changed the credentials or rotated the session secret (a password
        # change, say) and set its own cookie. Re-read the live config: never overwrite a session cookie
        # the handler set, and never sign one with a secret that is no longer current (IN-01).
        latest = request.app.state.settings.auth
        if _response_sets_session_cookie(response) or not same_basic_credentials(auth, latest):
            return response
        if not secrets.compare_digest(
            latest.session_secret.get_secret_value().encode(), current.session_secret.get_secret_value().encode()
        ):
            return response
        session_value = sign_session(username, latest.session_secret.get_secret_value())
        response.set_cookie(
            "triggarr_session",
            session_value,
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
        )
        return response
