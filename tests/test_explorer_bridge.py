"""Desktop operation admission tests without a GUI."""

import asyncio
from unittest.mock import Mock

from networkforge.explorer.bridge import dispatch
from networkforge.explorer.policy import Policy
from networkforge.explorer.services import Services


def test_bridge_rejects_unknown_and_unauthorized_operations() -> None:
    async def run() -> None:
        observe = Mock()
        services = Services(Policy(), observe)
        try:
            for path in ("../../etc/passwd", "https://example.com", "shell"):
                assert (await dispatch(services, path, "GET", "null"))["status"] == 404
            result = await dispatch(
                services, "discovery", "POST", '{"cidr":"192.168.1.0/24","authorized":true}'
            )
            assert result["status"] == 403
            assert (await dispatch(services, "discovery", "POST", "{}"))["status"] == 422
            assert (await dispatch(services, "discovery", "POST", "x" * 4097))["status"] == 413
            observe.assert_not_called()
        finally:
            await services.close()

    asyncio.run(run())
