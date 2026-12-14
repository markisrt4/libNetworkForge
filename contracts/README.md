# NetworkForge application contracts

The OpenAPI 3.1 document describes the existing HTTPS API, not proposed VPN
control endpoints. The current cookie and header names are retained for wire
compatibility. The server also requires the configured exact Origin for
mutations, a trusted HTTPS connection and a direct management LAN peer.

The core library remains independently installable. Shared backend and
simulation modules are source-deployed for now. Impact owns appliance
configuration, static presentation and deployment. The JavaScript internet
adapter is shared; the portal contains a distribution copy checked by tests.
No API compatibility or hardware certification is implied by this extraction.
