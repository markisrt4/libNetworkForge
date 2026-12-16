"""! @brief Restricted desktop operation dispatcher, independent of GUI and HTTP."""

import re
from typing import Any

from pydantic import ValidationError

from ..discovery import address_summary, diagnose, scan
from ..discovery.inspection import is_vpn
from .jobs import Diagnostic, Discovery, Kind
from .models import Overview, _eligible
from .services import OperationError, Services


async def dispatch(
    services: Services, path: str, method: str, body: str
) -> dict[str, Any]:
    """! @brief Execute an explicitly allowed desktop operation.

    @param services Shared application services.
    @param path Exact operation identifier.
    @param method Operation verb.
    @param body Bounded JSON options.
    @return JSON-compatible response envelope.
    """
    try:
        if len(path) > 100 or len(body.encode()) > 4096:
            raise OperationError(413, "Request too large.")
        if method == "GET" and body == "null":
            if path == "network/status":
                data = await services.reads.read()
                overview = Overview(
                    snapshot=data,
                    summary=address_summary(data),
                    vpn_interfaces=[link["name"] for link in data["interfaces"] if is_vpn(link)],
                    subnets=_eligible(data, services.policy),
                )
                return {"ok": True, "data": overview.model_dump(mode="json")}
            if path == "discovery":
                return {
                    "ok": True,
                    "data": [
                        job.model_dump(mode="json")
                        for job in reversed(services.jobs.rows.values())
                        if job.kind == "discovery"
                    ],
                }
        if method == "POST":
            if path == "discovery":
                job = await services.start_discovery(Discovery.model_validate_json(body), scan)
                return {"ok": True, "data": job.model_dump(mode="json")}
            if path == "network/diagnostics":
                job = await services.start_diagnostics(
                    Diagnostic.model_validate_json(body),
                    lambda state, host, internet, timeout, retries: diagnose(
                        state, host, internet, timeout, retries=retries
                    ),
                )
                return {"ok": True, "data": job.model_dump(mode="json")}
        match = re.fullmatch(r"(discovery|network/diagnostics)/([0-9a-f]{32})", path)
        if match and method in ("GET", "DELETE") and body == "null":
            kind: Kind = "discovery" if match[1] == "discovery" else "diagnostics"
            job = services.find(match[2], kind)
            if method == "DELETE":
                job = await services.jobs.cancel(job)
            return {"ok": True, "data": job.model_dump(mode="json")}
        raise OperationError(404, "Unknown operation.")
    except OperationError as exc:
        return {"ok": False, "status": exc.status, "error": str(exc)}
    except ValidationError:
        return {"ok": False, "status": 422, "error": "Invalid operation options."}
    except OverflowError:
        return {"ok": False, "status": 429, "error": "Queue full. Try later."}
    except TimeoutError:
        return {"ok": False, "status": 504, "error": "Inspection timed out."}
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        return {"ok": False, "status": 500, "error": "Local operation failed."}
