"""Fire-and-forget asyncio tasks that are not lost mid-run.

The event loop keeps only a weak reference to a task, so a task nobody holds can be
garbage-collected before it finishes. Work that outlives its request (a trace insert,
a session title, an answer whose visitor disconnected) is held here until it is done.
"""

import asyncio
from typing import Any, Coroutine

_running: set[asyncio.Task] = set()


def keep_task(coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
    """Schedule `coro` and hold a reference to it until it finishes."""
    task = asyncio.create_task(coro)
    _running.add(task)
    task.add_done_callback(_running.discard)
    return task
