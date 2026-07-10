"""In-process pub-sub broadcast registry for live notification delivery
(Plan 5 Task 7, Global Constraints "Notification WS").

Single-process monolith ambition only: subscribers and publishers must live
in the same Python process (see `deploy/docker-compose.yml` — one `backend`
container, one uvicorn process). If this service ever scales to multiple
worker processes, each process would own a disjoint in-memory registry and a
user connected to worker A would never see an event published by worker B's
scheduler job. Fixing that would require a real broker (Redis pub-sub, etc.)
— explicitly out of scope for this project.

`app.notify.transport` is the only publisher (it owns turning a `pending`
`NotificationDelivery` row into a bus event); `app.api.notify_ws` is the only
subscriber (one queue per open WebSocket connection). Queues are bounded and
`publish` never awaits/blocks on a full queue — a slow or stuck consumer
must never stall the scheduler's tick/forecast/maintenance jobs, so an event
is simply dropped for that one subscriber (logged at warning) rather than
backing up the publisher.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)

# Small on purpose: a subscriber is one live WebSocket loop that drains its
# queue every tick of the re-auth/event loop (see notify_ws.py); anything
# backing up past a handful of events means the consumer is stuck, not busy.
QUEUE_MAXSIZE = 32

_subscribers: dict[int, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)


def subscribe(user_id: int) -> asyncio.Queue[dict[str, Any]]:
    """Register a new queue for `user_id` and return it. Caller must
    `unsubscribe` the same queue when done (e.g. in a `finally` block)."""
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=QUEUE_MAXSIZE)
    _subscribers[user_id].add(queue)
    return queue


def unsubscribe(user_id: int, queue: asyncio.Queue[dict[str, Any]]) -> None:
    """Idempotent: safe to call even if `queue` was never subscribed, or was
    already removed (e.g. double-cleanup on a connection that errors twice)."""
    queues = _subscribers.get(user_id)
    if queues is None:
        return
    queues.discard(queue)
    if not queues:
        _subscribers.pop(user_id, None)


async def publish(user_id: int, event: dict[str, Any]) -> None:
    """Put `event` on every queue currently subscribed for `user_id`.

    No-op (not an error) if nobody is subscribed — most of the time the
    target user has no open WebSocket, which is fine: `NotificationDelivery`
    stays the durable record (see `app.notify.transport` module docstring),
    this bus is purely best-effort live plumbing on top of it.
    """
    for queue in list(_subscribers.get(user_id, ())):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning(
                "notification bus queue full for user_id=%s; dropping event (type=%s)",
                user_id,
                event.get("type"),
            )
