"""! @brief Shared snapshot and operation lifecycle for Explorer transports."""

import asyncio
import time
from collections.abc import Callable
from typing import TypeVar

from ..discovery import Snapshot
from .jobs import Jobs
from .policy import Policy

T = TypeVar("T")


class Reads:
    """! @brief Coalesce snapshot reads and bound outstanding thread operations."""

    def __init__(self, workers: int, observe: Callable[[], Snapshot]) -> None:
        """! @brief Create independent read and probe limits.

        @param self Read manager.
        @param workers Diagnostic worker count.
        @param observe Snapshot provider.
        """
        self.observe = observe
        self.lock = asyncio.Lock()
        self.cached: Snapshot | None = None
        self.until = 0.0
        self.slots = asyncio.Semaphore(workers + 1)
        self.pending: set[asyncio.Task[object]] = set()

    async def thread(self, fn: Callable[[], T]) -> T:
        """! @brief Keep cancelled thread work charged until it actually stops.

        @param self Read manager.
        @param fn Bounded synchronous operation.
        @return Worker result.
        """
        await self.slots.acquire()
        task = asyncio.create_task(asyncio.to_thread(fn))
        self.pending.add(task)

        def done(t: asyncio.Task[object]) -> None:
            self.pending.discard(t)
            self.slots.release()
            if not t.cancelled():
                t.exception()

        task.add_done_callback(done)
        return await asyncio.shield(task)

    async def read(self) -> Snapshot:
        """! @brief Read the current snapshot with a short shared cache.

        @param self Read manager.
        @return Network observations.
        """
        async with asyncio.timeout(12), self.lock:
            if self.cached is None or time.monotonic() >= self.until:
                self.cached = await self.thread(self.observe)
                self.until = time.monotonic() + 2
            if self.cached is None:
                raise RuntimeError("Missing snapshot")
            return self.cached



class Services:
    """! @brief Own one bounded job registry and snapshot cache."""

    def __init__(self, policy: Policy, observe: Callable[[], Snapshot]) -> None:
        """! @brief Initialize shared services without performing network operations.

        @param self Service owner.
        @param policy Trusted operation limits.
        @param observe Snapshot provider.
        """
        self.jobs = Jobs(policy.workers, policy.capacity, policy.retention)
        self.reads = Reads(policy.workers, observe)

    async def close(self) -> None:
        """! @brief Cancel jobs and drain outstanding reads.

        @param self Service owner.
        """
        await self.jobs.close()
        await asyncio.gather(*self.reads.pending, return_exceptions=True)
