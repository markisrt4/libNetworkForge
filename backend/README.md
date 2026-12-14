# NetworkForge application backend

The InternetService and SessionService modules contain transport-independent
application logic. HTTP adapters enforce trusted LAN HTTPS metadata, session
authorization and exact origin checks. Direct callers must establish equivalent
authorization before invoking internet operations.

The simulation injects an in-memory radio and explicitly synthetic evidence.
Never configure the synthetic evidence source on a real appliance.

The existing core wheel remains independent. The backend is currently deployed
from source by product deployment scripts; standalone distribution is pending.
The public HTTP contract lives in the repository-level contracts directory.
