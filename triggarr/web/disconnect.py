"""Client-disconnect watch for request handlers.

A client disconnect does not cancel a request handler: the handler keeps
running and only finds out about the disconnect if it asks. This watch lets a
handler learn that the client went away while it was awaiting something slow
(for example a password check).

Start it only after the request body has been fully read: from then on the only
message ``receive()`` can still deliver is ``http.disconnect``.

``Request.is_disconnected()`` is deliberately not used. Under any
``BaseHTTPMiddleware`` layer it reports False after the client has gone, because
it polls ``receive`` inside an already-cancelled scope. A background task that
simply awaits ``receive()`` does see the disconnect message in every stack.

A failed watch counts as "client not gone". Callers refund an attempt only when
its password was correct, so provoking a watch fault gains nothing, while the
opposite choice would turn any watch fault into failed sign-ins for correct
passwords. The failure is logged once with the leaf exception type name only.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from loguru import logger
from starlette.types import Receive


def _leaf_type_name(exc: BaseException) -> str:
    """Return the type name of the innermost exception behind single-member groups."""
    while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return type(exc).__name__


class ClientDisconnectWatch:
    """Background task that waits for an ``http.disconnect`` message."""

    def __init__(self, receive: Receive) -> None:
        self._receive = receive
        self._gone = False
        self._task: asyncio.Task[None] = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            while True:
                message = await self._receive()
                if message.get("type") == "http.disconnect":
                    self._gone = True
                    return
        except Exception as exc:
            logger.warning("Client disconnect watch failed: {}", _leaf_type_name(exc))

    def client_gone(self) -> bool:
        """True only when the watch saw an ``http.disconnect`` message."""
        return self._gone

    async def aclose(self) -> None:
        """Cancel the watching task and wait for it to end.

        The watch task's own cancellation is absorbed, but a cancellation aimed
        at the calling task while it waits here still propagates: ``asyncio.wait``
        never raises the awaited task's outcome, so a ``CancelledError`` out of it
        can only be the caller's.
        """
        self._task.cancel()
        await asyncio.wait({self._task})
        if not self._task.cancelled():
            self._task.result()  # surface any non-cancellation failure, as awaiting the task did


@contextlib.asynccontextmanager
async def watch_client_disconnect(receive: Receive) -> AsyncIterator[ClientDisconnectWatch]:
    """Watch for a client disconnect for the duration of the block."""
    watch = ClientDisconnectWatch(receive)
    try:
        yield watch
    finally:
        await watch.aclose()
