"""Base async HTTP client for *arr applications."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextvars import ContextVar
from enum import StrEnum
from typing import Any

import httpx
import pydantic
from loguru import logger
from pydantic import SecretStr

from triggarr.models.arr import GrabEvent, PaginatedResponse, RawPaginatedResponse, SystemStatus, Tag


def _sanitize_exc(exc: Exception) -> str:
    """Return a safe, type-based summary of an exception for storage.

    Avoids storing raw str(exc) which may contain internal paths, URLs,
    or API keys that bypass the loguru redacting sink. Lives in clients/
    so client modules (e.g. SonarrClient) can use it without importing
    from search/, which would create a circular import.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "request timeout"
    if isinstance(exc, httpx.HTTPError):
        return f"HTTP error: {type(exc).__name__}"
    if isinstance(exc, pydantic.ValidationError):
        return f"validation error ({exc.error_count()} issues)"
    return type(exc).__name__


class CommandDeliveryUnconfirmed(Exception):
    """A search command may or may not have reached the *arr app.

    ``reason`` is already sanitized (the output of ``_sanitize_exc``) and is
    the only text callers may log or store. ``http_5xx`` is True when the app
    answered the command with an explicit HTTP 5xx reply (as opposed to a
    timeout or dropped connection). Deliberately NOT an ``httpx.HTTPError``
    so no generic handler can mistake it for a failure.
    """

    def __init__(self, reason: str, *, http_5xx: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.http_5xx = http_5xx


# Called immediately before each search-command attempt, so the caller can start
# the search's tracking window at the attempt that may have reached the app
# rather than at a first attempt that provably never left (Greptile 4744348990,
# PR #68). Set per task by the search engine; None everywhere else.
command_attempt_hook: ContextVar[Callable[[], None] | None] = ContextVar("command_attempt_hook", default=None)


def _note_command_attempt() -> None:
    hook = command_attempt_hook.get()
    if hook is not None:
        hook()


# Allowlist of transport errors proven to occur before any request bytes are
# written. Anything not listed is treated as "may have reached the app".
#   ConnectError / ConnectTimeout: raised in httpcore AsyncHTTPConnection._connect,
#     before the request is written.
#   PoolTimeout: raised in wait_for_connection while the request has no
#     connection assigned.
#   UnsupportedProtocol: raised at the top of handle_async_request, before the
#     request is queued or given a connection.
_NEVER_SENT: tuple[type[httpx.TransportError], ...] = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.UnsupportedProtocol,
)


class CommandErrorKind(StrEnum):
    """How a failed search-command request is handled."""

    NEVER_SENT = "never_sent"  # provably never left Triggarr: safe to send once more
    REJECTED = "rejected"  # the app answered 4xx (or a redirect): a definite failure
    UNCONFIRMED = "unconfirmed"  # may have reached the app (every 5xx reply included): never resend


def _classify_command_error(exc: httpx.HTTPError) -> CommandErrorKind:
    """Classify a failed search-command request as never sent, rejected or unconfirmed.

    The decision is made from the ORIGINAL exception object (type and status
    code), never from sanitized or message text. The default is the fail-safe
    direction: when unsure, do not resend. Every 5xx reply counts as
    unconfirmed because the app may already have started the search.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code >= 500:
            return CommandErrorKind.UNCONFIRMED
        return CommandErrorKind.REJECTED
    if isinstance(exc, _NEVER_SENT):
        return CommandErrorKind.NEVER_SENT
    return CommandErrorKind.UNCONFIRMED


class ArrClient(ABC):
    """Base httpx async client wrapping *arr API communication.

    Provides paginated fetching, retry logic, and connection validation.
    Subclasses set ``_app_name`` and define endpoint-specific methods.
    """

    _status_path: str = "/api/v3/system/status"
    """API path for system/status endpoint. Override in subclasses with different API versions."""

    def __init__(self, base_url: str, api_key: SecretStr, timeout: float = 30.0, page_size: int = 50) -> None:
        if not isinstance(api_key, SecretStr):
            raise TypeError("api_key must be a pydantic SecretStr")
        self._app_name: str = ""
        self._page_size = page_size
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "X-Api-Key": api_key.get_secret_value(),
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(timeout),
        )

    # ------------------------------------------------------------------
    # Low-level HTTP methods
    # ------------------------------------------------------------------

    async def _request_with_retry(
        self, method: str, path: str, **kwargs: Any
    ) -> httpx.Response:
        """Execute an HTTP request with a single retry on failure.

        On the first failure (HTTP status error, connection error, or timeout),
        wait 2 seconds and retry once.  If the retry also fails, log a warning
        and re-raise the exception.
        """
        try:
            response = await self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except (httpx.HTTPStatusError, httpx.TransportError):
            logger.debug(
                "{app}: Request to {path} failed, retrying in 2s",
                app=self._app_name,
                path=path,
            )
            await asyncio.sleep(2)
            try:
                response = await self._client.request(method, path, **kwargs)
                response.raise_for_status()
                return response
            except (httpx.HTTPStatusError, httpx.TransportError) as exc:
                logger.warning(
                    "{app}: Retry failed for {path}: {exc}",
                    app=self._app_name,
                    path=path,
                    exc=(
                        f"HTTP {exc.response.status_code}"
                        if isinstance(exc, httpx.HTTPStatusError)
                        else type(exc).__name__
                    ),
                )
                raise

    async def get(self, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
        """Send a GET request to the *arr API."""
        return await self._request_with_retry("GET", path, params=params)

    async def post(self, path: str, json_data: dict[str, Any]) -> httpx.Response:
        """Send a search command to the *arr API without ever blindly resending it.

        Rules (D-00c, D-01, D-03): a request that provably never left
        Triggarr (connect failure, connect or pool timeout) is retried once
        after 2s; a request that may have reached the app (read/write errors,
        protocol errors, any HTTP 5xx reply) is never resent and raises
        ``CommandDeliveryUnconfirmed``; 4xx fail at once. At most two requests
        are made, and the second only follows a never-sent failure. Any new
        caller that is not a command with delivery side effects needs its own
        review.
        """
        try:
            _note_command_attempt()
            response = await self._client.request("POST", path, json=json_data)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            kind = _classify_command_error(exc)
            if kind is CommandErrorKind.REJECTED:
                raise
            if kind is not CommandErrorKind.NEVER_SENT:
                raise CommandDeliveryUnconfirmed(
                    _sanitize_exc(exc), http_5xx=isinstance(exc, httpx.HTTPStatusError)
                ) from None
            logger.debug(
                "{app}: Search command to {path} never left Triggarr ({exc}), retrying once in 2s",
                app=self._app_name,
                path=path,
                exc=_sanitize_exc(exc),
            )
        await asyncio.sleep(2)
        try:
            _note_command_attempt()
            response = await self._client.request("POST", path, json=json_data)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            if _classify_command_error(exc) not in (CommandErrorKind.NEVER_SENT, CommandErrorKind.REJECTED):
                raise CommandDeliveryUnconfirmed(
                    _sanitize_exc(exc), http_5xx=isinstance(exc, httpx.HTTPStatusError)
                ) from None
            logger.warning(
                "{app}: Retry failed for {path}: {exc}",
                app=self._app_name,
                path=path,
                exc=_sanitize_exc(exc),
            )
            raise

    # ------------------------------------------------------------------
    # Non-paginated list fetching
    # ------------------------------------------------------------------

    async def get_json_list(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch a non-paginated JSON array from an *arr endpoint.

        Used for per-item endpoints (e.g. ``/api/v3/history/movie``,
        ``/api/v3/history/series``) that return a flat JSON array
        instead of a paginated envelope.
        """
        response = await self.get(path, params=params)
        data = response.json()
        if not isinstance(data, list):
            raise ValueError(
                f"Expected JSON array from {path}, got {type(data).__name__}"
            )
        logger.debug(
            "Fetched {count} items from {path}",
            count=len(data),
            path=path,
        )
        return data

    # ------------------------------------------------------------------
    # Tag fetching
    # ------------------------------------------------------------------

    async def get_tags(self) -> list[Tag]:
        """Fetch all tags from the *arr instance.

        Calls ``/api/v3/tag`` which returns a flat JSON array of
        ``{id, label}`` objects.  Each item is validated into a
        :class:`Tag` model.
        """
        data = await self.get_json_list("/api/v3/tag")
        return [Tag.model_validate(item) for item in data]

    # ------------------------------------------------------------------
    # Lightweight count
    # ------------------------------------------------------------------

    async def get_total_records(self, path: str) -> int:
        """Return ``totalRecords`` from a paginated endpoint without fetching all pages.

        Requests a single page with ``pageSize=1`` and reads the
        ``totalRecords`` field from the paginated response envelope.
        """
        params: dict[str, Any] = {"page": 1, "pageSize": 1, "sortKey": "id"}
        response = await self.get(path, params=params)
        data = PaginatedResponse.model_validate(response.json())
        return data.totalRecords

    # ------------------------------------------------------------------
    # Paginated fetching
    # ------------------------------------------------------------------

    async def get_paginated(
        self,
        path: str,
        page_size: int | None = None,
        extra_params: dict[str, Any] | None = None,
        *,
        allow_non_object_records: bool = False,
    ) -> list[Any]:
        """Fetch all pages from a paginated *arr endpoint.

        Pages are 1-indexed.  Pagination terminates when the response
        contains zero records or when all records have been retrieved.
        Uses ``self._page_size`` as default when *page_size* is not provided.

        By default every record must be an object, and one that is not
        rejects the page (pydantic.ValidationError). With
        ``allow_non_object_records=True`` the records are returned as sent,
        so a caller that skips and counts bad records per item (the search
        cycles, ROBUST-01) still gets the rest of the page.
        """
        page_model = RawPaginatedResponse if allow_non_object_records else PaginatedResponse
        all_records: list[Any] = []
        page = 1
        extra = extra_params or {}
        effective_page_size = page_size if page_size is not None else self._page_size
        total_records: int | None = None

        while True:
            params: dict[str, Any] = {
                "page": page,
                "pageSize": effective_page_size,
                "sortKey": "id",
                **extra,
            }
            response = await self.get(path, params=params)
            data = page_model.model_validate(response.json())

            # Lock totalRecords from first page to prevent infinite loops
            if total_records is None:
                total_records = data.totalRecords

            # Handle zero total records immediately
            if total_records == 0:
                logger.debug(
                    "Fetched 0 items from {path} (0 total)",
                    path=path,
                )
                return []

            all_records.extend(data.records)

            # Terminate when we have all records or page came back empty
            if len(data.records) == 0 or page * effective_page_size >= total_records:
                break

            page += 1

        logger.debug(
            "Fetched {count} items from {path} ({total} total)",
            count=len(all_records),
            path=path,
            total=total_records,
        )
        return all_records

    # ------------------------------------------------------------------
    # Connection validation
    # ------------------------------------------------------------------

    async def validate_connection(self) -> bool:
        """Validate the connection to the *arr application.

        Calls the system/status endpoint (``_status_path`` class attribute)
        and returns True on success.  Returns False (with appropriate logging)
        for auth failures, connection errors, and timeouts.
        """
        try:
            response = await self._client.get(self._status_path)
            response.raise_for_status()
            status = SystemStatus.model_validate(response.json())
            logger.info(
                "Connected to {app} v{version}",
                app=self._app_name,
                version=status.version,
            )
            return True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                logger.error(
                    "{app}: API key is invalid (401 Unauthorized)",
                    app=self._app_name,
                )
            else:
                logger.warning(
                    "{app}: Unexpected HTTP error: {status}",
                    app=self._app_name,
                    status=exc.response.status_code,
                )
            return False
        except httpx.ConnectError:
            logger.warning(
                "{app}: Connection refused at configured URL",
                app=self._app_name,
            )
            return False
        except httpx.TimeoutException:
            logger.warning(
                "{app}: Connection timed out (30s)",
                app=self._app_name,
            )
            return False
        except pydantic.ValidationError as exc:
            logger.warning(
                "{app}: Unexpected API response format ({count} validation error(s))",
                app=self._app_name,
                count=exc.error_count(),
            )
            return False

    # ------------------------------------------------------------------
    # Abstract methods — must be implemented by subclasses
    # ------------------------------------------------------------------

    @abstractmethod
    async def get_grab_history(self, item_id: int) -> list[GrabEvent]:
        """Fetch grab history for a specific item from the *arr instance.

        Must be implemented by each subclass with the appropriate API path
        and response parsing for that application.
        """
        ...

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self) -> None:
        """Close the underlying httpx client."""
        await self._client.aclose()

    async def __aenter__(self) -> ArrClient:
        return self  # type: ignore[return-value]  # returns Self at runtime; use Self when 3.11 is min

    async def __aexit__(self, *args: Any) -> None:
        await self.close()
