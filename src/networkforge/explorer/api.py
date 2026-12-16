"""! @brief Versioned inspection and job API with same-origin local assets."""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from ipaddress import IPv4Network
from pathlib import Path
from threading import Event
from typing import Annotated, TypeVar

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi import Path as Param
from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as HTTPError

from ..discovery import (
    Address,
    AddressSummary,
    DiscoveryError,
    Link,
    Neighbor,
    Route,
    Rule,
    Snapshot,
    address_summary,
    diagnose,
    scan,
    snapshot,
)
from ..discovery.diagnostics import _stop
from ..discovery.inspection import is_vpn
from ..discovery.local import connected_interface
from .jobs import Diagnostic, Discovery, Job, Jobs, Kind, Result
from .security import Guard, Policy, error

ROOT = Path(__file__).parent / "static"
NET = "/api/v1/network"
DISC = "/api/v1/discovery"
DIAG = NET + "/diagnostics"
Key = Annotated[str, Param(pattern="^[0-9a-f]{32}$")]
T = TypeVar("T")


class Routing(BaseModel):
    """! @brief All next hops and routing policy."""

    routes: list[Route]
    defaults: list[Route]
    rules: list[Rule]


class Servers(BaseModel):
    """! @brief Visible resolver addresses."""

    configured: list[str]
    upstream: list[str]


class Subnet(BaseModel):
    """! @brief Operator-approved directly connected range."""

    cidr: str
    interface: str


class Overview(BaseModel):
    """! @brief Consolidated snapshot and interface roles."""

    snapshot: Snapshot
    summary: AddressSummary
    vpn_interfaces: list[str]
    subnets: list[Subnet]


class Health(BaseModel):
    """! @brief Process readiness independent of network connectivity."""

    ready: bool = True


def _eligible(data: Snapshot, policy: Policy) -> list[Subnet]:
    result = []
    for cidr in policy.allowed:
        try:
            result.append(Subnet(cidr=cidr, interface=connected_interface(data, IPv4Network(cidr))))
        except DiscoveryError:
            continue
    return result


class Reads:
    """! @brief Coalesce snapshot reads and bound outstanding thread operations."""

    def __init__(self, workers: int) -> None:
        """! @brief Create independent read and probe limits.

        @param self Read manager.
        @param workers Diagnostic worker count.
        """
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
                self.cached = await self.thread(lambda: snapshot())
                self.until = time.monotonic() + 2
            if self.cached is None:
                raise RuntimeError("Missing snapshot")
            return self.cached


DEFAULT = Policy()


def create_app(policy: Policy = DEFAULT) -> FastAPI:
    """! @brief Construct one Explorer instance without running network operations.

    @param policy Validated operator settings.
    @return ASGI application with local OpenAPI schema.
    """
    jobs = Jobs(policy.workers, policy.capacity, policy.retention)
    reads = Reads(policy.workers)
    guard = Guard(policy)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await jobs.close()
            await asyncio.gather(*reads.pending, return_exceptions=True)

    app = FastAPI(
        title="NetworkForge Explorer",
        version="1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def admission(
        request: Request, call: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response
        try:
            async with asyncio.timeout(15):
                response = guard.reject(request) or await call(request)
        except TimeoutError:
            response = error(504, "Inspection timed out.")
        except OverflowError:
            response = error(429, "Queue full. Try later.")
        except (ResponseValidationError, OSError, ValueError, RuntimeError, KeyError, TypeError):
            response = error(500, "Local operation failed. Check host capabilities.")
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, "Invalid request. Check fields, types and limits.")

    @app.exception_handler(HTTPError)
    async def http_error(_: Request, exc: HTTPError) -> JSONResponse:
        return error(exc.status_code, str(exc.detail))

    @app.get("/", include_in_schema=False)
    async def home() -> FileResponse:
        return FileResponse(ROOT / "index.html")

    app.mount("/assets", StaticFiles(directory=ROOT), name="assets")

    @app.get("/api/v1/health")
    async def health() -> Health:
        return Health()

    @app.get(NET + "/status")
    async def status() -> Overview:
        data = await reads.read()
        return Overview(
            snapshot=data,
            summary=address_summary(data),
            vpn_interfaces=[link["name"] for link in data["interfaces"] if is_vpn(link)],
            subnets=_eligible(data, policy),
        )

    @app.get(NET + "/interfaces")
    async def interfaces() -> list[Link]:
        return (await reads.read())["interfaces"]

    @app.get(NET + "/addresses")
    async def addresses() -> list[Address]:
        return (await reads.read())["addresses"]

    @app.get(NET + "/routes")
    async def routes() -> Routing:
        data = await reads.read()
        return Routing(routes=data["routes"], defaults=data["defaults"], rules=data["rules"])

    @app.get(NET + "/gateways")
    async def gateways() -> list[str]:
        return (await reads.read())["gateways"]

    @app.get(NET + "/dns")
    async def dns() -> Servers:
        data = await reads.read()
        return Servers(configured=data["dns"], upstream=data.get("upstream_dns", []))

    @app.get(NET + "/neighbors")
    async def neighbors() -> list[Neighbor]:
        return (await reads.read())["neighbors"]

    @app.get(NET + "/connectivity")
    async def connectivity() -> AddressSummary:
        data = await reads.read()
        for job in reversed(list(jobs.rows.values())):
            if isinstance(job.result, dict):
                return address_summary(data, job.result)
        return address_summary(data)

    @app.get(NET + "/subnets")
    async def subnets() -> list[Subnet]:
        return _eligible(await reads.read(), policy)

    def find(key: str, kind: Kind) -> Job:
        job = jobs.rows.get(key)
        if not job or job.kind != kind:
            raise HTTPException(404, "Operation missing or expired.")
        return job

    @app.post(DIAG, status_code=202)
    async def start_diagnostics(options: Diagnostic) -> Job:
        async def run(stop: Event) -> Result:
            state = await reads.read()
            _stop.set(stop)
            return await reads.thread(
                lambda: diagnose(
                    state,
                    policy.hostname,
                    policy.internet,
                    options.probe_timeout,
                    retries=options.retries,
                )
            )

        return jobs.submit(Job(kind="diagnostics"), options, run)

    @app.get(DIAG + "/{id}")
    async def diagnostic(id: Key) -> Job:
        return find(id, "diagnostics")

    @app.delete(DIAG + "/{id}")
    async def cancel_diagnostics(id: Key) -> Job:
        return await jobs.cancel(find(id, "diagnostics"))

    @app.post(DISC, status_code=202)
    async def start_discovery(options: Discovery) -> Job:
        if not options.authorized or options.cidr not in policy.allowed:
            raise HTTPException(403, "Authorize an approved local network.")
        try:
            interface = connected_interface(await reads.read(), IPv4Network(options.cidr))
        except DiscoveryError as exc:
            raise HTTPException(409, "Network no longer connected.") from exc

        async def run(_: Event) -> Result:
            return await scan(
                options.cidr,
                authorized=True,
                timeout=options.timeout,
                max_addresses=policy.max_addresses,
                mdns=options.mdns,
                reverse_dns=options.reverse_dns,
                manufacturer=options.manufacturer,
                expected_interface=interface,
            )

        return jobs.submit(
            Job(kind="discovery", cidr=options.cidr, interface=interface), options, run
        )

    @app.get(DISC)
    async def history() -> list[Job]:
        return [j for j in reversed(jobs.rows.values()) if j.kind == "discovery"]

    @app.get(DISC + "/{id}")
    async def discovery(id: Key) -> Job:
        return find(id, "discovery")

    @app.delete(DISC + "/{id}")
    async def cancel_discovery(id: Key) -> Job:
        return await jobs.cancel(find(id, "discovery"))

    return app
