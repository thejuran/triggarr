"""Stdlib-only wrong-password sign-in sender for the compatibility harness.

Runs inside a throwaway container (the shipped image's Python, script mounted
read-only) so sign-in attempts come from a second real source address, and
locally for the sign-in burst. It can only ever send the fixed wrong password:
there is no argument that accepts a password, so no real credential can be
passed. It prints exactly one JSON line of status counts and never a header or
a body.
"""

from __future__ import annotations

import argparse
import base64
import json
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

WRONG_PASSWORD = "wrong-password"
_XFF_RANGES = ("192.0.2", "198.51.100", "203.0.113")
_TIMEOUT = 15.0


def xff_for(i: int) -> str:
    """Return a documentation-range address, distinct for 762 consecutive values of ``i``."""
    prefix = _XFF_RANGES[i % len(_XFF_RANGES)]
    return f"{prefix}.{(i // len(_XFF_RANGES)) % 254 + 1}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _build_opener(insecure: bool) -> urllib.request.OpenerDirector:
    handlers: list[Any] = [_NoRedirect()]
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        handlers.append(urllib.request.HTTPSHandler(context=context))
    return urllib.request.build_opener(*handlers)


def _send_one(opener: urllib.request.OpenerDirector, args: argparse.Namespace, index: int) -> int | None:
    """Send one wrong-password attempt; return the status code, or None on a connection error."""
    headers: dict[str, str] = {}
    data: bytes | None = None
    method = "GET"
    if args.mode == "forms":
        method = "POST"
        data = urllib.parse.urlencode({"username": args.username, "password": WRONG_PASSWORD}).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        token = base64.b64encode(f"{args.username}:{WRONG_PASSWORD}".encode()).decode()
        headers["Authorization"] = f"Basic {token}"
    if args.vary_xff:
        headers["X-Forwarded-For"] = xff_for(index)
    if args.origin:
        headers["Origin"] = args.origin
    request = urllib.request.Request(args.url, data=data, headers=headers, method=method)  # noqa: S310 - scheme checked
    try:
        with opener.open(request, timeout=_TIMEOUT) as response:
            response.read()
            return int(response.status)
    except urllib.error.HTTPError as exc:
        exc.close()
        return int(exc.code)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send wrong-password sign-ins and report status counts.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--mode", choices=("forms", "basic"), default="forms")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--username", default="nobody")
    parser.add_argument("--vary-xff", action="store_true")
    parser.add_argument("--origin", default=None)
    parser.add_argument("--insecure", action="store_true")
    args = parser.parse_args(argv)
    if not args.url.startswith(("http://", "https://")):
        parser.error("--url must start with http:// or https://")
    if args.count < 1 or args.concurrency < 1:
        parser.error("--count and --concurrency must be at least 1")

    opener = _build_opener(args.insecure)
    statuses: Counter[str] = Counter()
    errors = 0
    started = time.monotonic()

    def record(code: int | None) -> None:
        nonlocal errors
        if code is None:
            errors += 1
        else:
            statuses[str(code)] += 1

    if args.duration is not None:
        deadline = started + args.duration
        counter = iter(range(10**9))

        def worker() -> list[int | None]:
            results: list[int | None] = []
            while time.monotonic() < deadline:
                results.append(_send_one(opener, args, next(counter)))
            return results

        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            for future in [pool.submit(worker) for _ in range(args.concurrency)]:
                for code in future.result():
                    record(code)
    else:
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            for code in pool.map(lambda i: _send_one(opener, args, i), range(args.count)):
                record(code)

    report = {"statuses": dict(statuses), "errors": errors, "elapsed": round(time.monotonic() - started, 3)}
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
