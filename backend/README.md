# NetworkForge application backend

The InternetService and SessionService modules contain transport-independent
application logic. HTTP adapters enforce trusted LAN HTTPS metadata, session
authorization and exact origin checks. Direct callers must establish equivalent
authorization before invoking internet operations.

The simulation injects an in-memory radio and explicitly synthetic evidence.
Never configure the synthetic evidence source on a real appliance.

The existing core wheel remains independent. The backend has its own distribution metadata. Build from the repository root
with `python -m build --wheel backend` and install alongside a compatible
libNetworkForge wheel. Linux radio deployments also require the system D-Bus
bindings and NetworkManager. Product deployment scripts continue to deploy
source for existing appliance compatibility. Wheel installation is not a
substitute for configuring the restricted services and HTTPS reverse proxy.
The public HTTP contract lives in the repository-level contracts directory.
