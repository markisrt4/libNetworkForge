"""! @brief Shared snapshot and operation lifecycle for Explorer transports."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from ipaddress import IPv4Network
from threading import Event
from typing import Protocol, TypeVar

from ..discovery import Device, DiscoveryError, Report, Snapshot
from ..discovery.diagnostics import _stop
from ..discovery.local import connected_interface
from .jobs import Diagnostic, Discovery, Job, Jobs, Kind, Result
from .policy import Policy

T = TypeVar("T")


class OperationError(Exception):
    """! @brief Safe transport-independent operation rejection."""

    def __init__(self, status: int, message: str) -> None:
        """! @brief Store a safe error description.

        @param self Error instance.
        @param status Transport-compatible status.
        @param message Safe description.
        """
        super().__init__(message)
        self.status = status


class ScanProvider(Protocol):
    """! @brief Typed discovery provider contract."""

    def __call__(
        self,
        cidr: str,
        *,
        authorized: bool,
        timeout: int,
        max_addresses: int,
        mdns: bool,
        reverse_dns: bool,
        manufacturer: bool,
        expected_interface: str,
    ) -> Awaitable[list[Device]]:
        """! @brief Execute an authorized scan."""
        ...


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
        self.policy = policy
        self.jobs = Jobs(policy.workers, policy.capacity, policy.retention)
        self.reads = Reads(policy.workers, observe)

    async def close(self) -> None:
        """! @brief Cancel jobs and drain outstanding reads.

        @param self Service owner.
        """
        await self.jobs.close()
        await asyncio.gather(*self.reads.pending, return_exceptions=True)

    def find(self, key: str, kind: Kind) -> Job:
        """! @brief Find a job of the requested kind.

        @param self Shared services.
        @param key Job identifier.
        @param kind Expected operation kind.
        @return Job record.
        """
        job = self.jobs.rows.get(key)
        if not job or job.kind != kind:
            raise OperationError(404, "Operation missing or expired.")
        return job

    async def start_diagnostics(
        self, options: Diagnostic, probe: Callable[[Snapshot, str, str | None, int, int], Report]
    ) -> Job:
        """! @brief Submit bounded diagnostics.

        @param self Shared services.
        @param options Validated diagnostic options.
        @param probe Diagnostic provider.
        @return Job record.
        """

        async def run(stop: Event) -> Result:
            state = await self.reads.read()
            _stop.set(stop)
            return await self.reads.thread(
                lambda: probe(
                    state,
                    self.policy.hostname,
                    self.policy.internet,
                    options.probe_timeout,
                    options.retries,
                )
            )

        return self.jobs.submit(Job(kind="diagnostics"), options, run)

    async def start_discovery(self, options: Discovery, scanner: ScanProvider) -> Job:
        """! @brief Authorize and submit discovery.

        @param self Shared services.
        @param options Validated discovery options.
        @param scanner Discovery provider.
        @return Job record.
        """
        if not options.authorized or options.cidr not in self.policy.allowed:
            raise OperationError(403, "Authorize an approved local network.")
        try:
            interface = connected_interface(await self.reads.read(), IPv4Network(options.cidr))
        except DiscoveryError as exc:
            raise OperationError(409, "Network no longer connected.") from exc

        async def run(_: Event) -> Result:
            return await scanner(
                options.cidr,
                authorized=True,
                timeout=options.timeout,
                max_addresses=self.policy.max_addresses,
                mdns=options.mdns,
                reverse_dns=options.reverse_dns,
                manufacturer=options.manufacturer,
                expected_interface=interface,
            )

        return self.jobs.submit(
            Job(kind="discovery", cidr=options.cidr, interface=interface), options, run
        )
