# Radio management and appliance integration

```mermaid
flowchart LR
    Hardware[Linux radios] --> Discovery[Sysfs and ethtool]
    Discovery --> Identity[Persistent selectors]
    Hardware --> Driver[iw and NetworkManager]
    Driver --> Qualification[Explicit role qualification]
    Identity --> Coordinator[Radio coordinator]
    Qualification --> Coordinator
    Coordinator --> Core[Upstream transactions]
    Core --> Broker[Private broker]
    Broker --> Service[Administration backend]
    Simulation[In-memory device] --> Service
    Service --> API[OpenAPI v1]
    API --> Client[JavaScript client]
    Client --> Product[Product applications]
```

<div class="forge-diagram-legend">

**Diagram legend**

- Arrows show observations and services supplied to each consumer.
- The simulator supplies a separate development instance of the application service. Production has no fallback to it.

</div>

## Identity and qualification

Use `radio_inventory.inventory()` for local engineering observations. Never send
its records to a browser. The nearest USB parent supplies the vendor and product
pair, optional serial and topology. Interface name, runtime address, PHY number,
driver and NetworkManager object path can change. A Selector checks every
constraint and requires exactly one match. A serial plus USB pair or a permanent
unicast address selects an adapter. Duplicated serials require more evidence.
An explicitly configured USB path plus model selects a port and cannot distinguish
a replacement of the same model. Missing fields remain empty. Driver pinning can
invalidate an otherwise suitable match after an upgrade.

The dedicated broker requires two operator-qualified permanent addresses.
It rebinds names on each job and checks the pinned mapping during that job.
USB-only selectors are available to platform consumers but cannot authorize a
NetworkManager profile requiring a permanent address. Legacy name-bound profiles
require the original name. New profiles use the permanent MAC constraint and an
explicit device object for activation. Before deployment exclude duplicate
permanent addresses and unrelated autoconnect profiles. NetworkManager performs
boot autoconnect outside the broker.

Driver advertisements come from iw. Channel tuples retain frequency, channel
number and regulatory restrictions. Check disabled, radar and no-IR flags
before qualification. Combination limits belong to individual alternatives.
NetworkManager security flags indicate advertised support. Missing flags mean
unknown. Neither cipher availability nor a supported combination proves reliable
operation. The broker rejects conflicting advertised modes. Without mode data
the configured role qualification remains necessary. The pure planner can
represent explicitly qualified shared operation. Live control requires separate
PHYs until channel coordination and AP continuity are qualified.

## Ownership and failure recovery

Run one broker per appliance. Its RadioCoordinator exclusively leases a plan
for a scan, connection operation or routing change inside the existing process
lifecycle lock. The AP remains reserved. Final verification checks AP identity,
active ownership and trial completion. Failed release quarantines the plan.
Under the same lock, startup and recovery revalidate identities and reconcile
only owned unsaved trials with an empty NetworkManager filename and autoconnect
disabled. Ambiguous state blocks recovery. Inspect profiles locally before any
manual remediation. Do not delete registry records to bypass an ownership error.
Other NetworkManager clients must be prevented from managing these devices.

For routing, status freshness, credentials and hardware acceptance see the
[appliance integration guide](../products/impact-vpn/documentation/internet-management.md).
