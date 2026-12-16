"""! @brief In-memory operation queue owned by one application lifespan."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from threading import Event
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from ..discovery import Device, DiscoveryError, Report

Kind = Literal["discovery", "diagnostics"]
Result = list[Device] | Report
Work = Callable[[Event], Awaitable[Result]]


class Options(BaseModel):
    """! @brief Strict client options shared by operations."""

    model_config = ConfigDict(extra="forbid", strict=True)
    timeout: int = Field(30, ge=1, le=120)


class Discovery(Options):
    """! @brief Explicit approval for one configured network."""

    cidr: str = Field(min_length=9, max_length=18)
    authorized: bool = False
    reverse_dns: bool = False
    mdns: bool = False
    manufacturer: bool = True
    retention: int = Field(600, ge=1, le=3600)


class Diagnostic(Options):
    """! @brief No destination or command parameters are accepted."""

    retries: int = Field(0, ge=0, le=4)
    probe_timeout: int = Field(3, ge=1, le=10)


class Job(BaseModel):
    """! @brief Public lifecycle and terminal result."""

    model_config = ConfigDict(validate_assignment=True)
    id: str = Field(default_factory=lambda: uuid4().hex)
    kind: Kind
    state: Literal["queued", "running", "completed", "failed", "cancelled", "timed_out"] = "queued"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None
    cidr: str | None = None
    interface: str | None = None
    result: Result | None = None
    error: str | None = None


class Jobs:
    """! @brief Bounded FIFO admission and terminal history."""

    def __init__(self, workers: int, capacity: int, retention: int) -> None:
        """! @brief Allocate worker slots without starting any probes.

        @param self Registry.
        @param workers Maximum active jobs.
        @param capacity Maximum total queued, active and retained jobs.
        @param retention Server retention cap in seconds.
        """
        self.slots = asyncio.Semaphore(workers)
        self.capacity = capacity
        self.retention = retention
        self.rows: dict[str, Job] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.expiry: dict[str, asyncio.TimerHandle] = {}

    def _forget(self, key: str) -> None:
        self.rows.pop(key, None)
        self.expiry.pop(key).cancel()

    def _finish(self, job: Job, ttl: int) -> None:
        job.finished_at = datetime.now(UTC)
        self.expiry[job.id] = asyncio.get_running_loop().call_later(
            min(self.retention, ttl), self._forget, job.id
        )

    def submit(self, job: Job, options: Options, work: Work) -> Job:
        """! @brief Admit work or reject overload without an unbounded backlog.

        @param self Registry.
        @param job New public record.
        @param options Timeout and storage preferences.
        @param work Cooperative operation factory.
        @return Initial job record.
        """
        if len(self.rows) >= self.capacity and self.expiry:
            self._forget(next(iter(self.expiry)))
        if len(self.rows) >= self.capacity or len(self.tasks) >= self.capacity:
            raise OverflowError
        self.rows[job.id] = job
        ttl = options.retention if isinstance(options, Discovery) else self.retention
        task = asyncio.create_task(self._run(job, options.timeout, work, ttl))
        self.tasks[job.id] = task
        task.add_done_callback(lambda _: self.tasks.pop(job.id, None))
        return job

    async def _run(self, job: Job, timeout: int, work: Work, ttl: int) -> None:
        stop = Event()
        try:
            async with asyncio.timeout(timeout), self.slots:
                job.state = "running"
                job.result = await work(stop)
                job.state = "completed"
        except TimeoutError:
            job.state = "timed_out"
            job.error = "Time limit reached."
        except asyncio.CancelledError:
            job.state = "cancelled"
        except DiscoveryError as exc:
            job.state = "failed"
            job.error = str(exc)
        except (RuntimeError, ValueError, OSError, LookupError, TypeError, ExceptionGroup):
            job.state = "failed"
            job.error = "Operation failed. Check local tools and permissions."
        finally:
            if job.state in ("queued", "running"):
                job.state = "failed"
                job.error = "Unexpected operation error."
            stop.set()
            if not job.finished_at:
                self._finish(job, ttl)

    async def cancel(self, job: Job) -> Job:
        """! @brief Stop outstanding work including tasks awaiting admission.

        @param self Registry.
        @param job Validated job in this registry.
        @return Final state.
        """
        task = self.tasks.get(job.id)
        if task and not job.finished_at:
            if not task.cancelling():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if not job.finished_at:
                job.state = "cancelled"
                self._finish(job, 1)
        return job

    async def close(self) -> None:
        """! @brief Drain outstanding tasks and remove retained data.

        @param self Registry.
        """
        await asyncio.gather(*(self.cancel(j) for j in list(self.rows.values())))
        for key in list(self.expiry):
            self._forget(key)
