# Architecture and safety model

## Layers

| Module | Responsibility |
| --- | --- |
| router_config | Typed TOML configuration |
| interface_probe, network_interface | Linux interface and capability discovery |
| router_manager | Configuration validation and legacy backend orchestration |
| router_if, router_status | Router abstraction and status data |
| network_manager_router | Existing name-based hotspot control and status |
| provisioning | Password validation, deterministic UUID and keyfile rendering |
| atomic_files, keyfile_store | Private atomic publication and managed keyfile storage |
| profile_store | Router-specific keyfile adapter |
| nm_backend | Shared NetworkManager discovery and lifecycle operations |
| hotspot_runtime | Managed hotspot operations under caller-held lock |
| dhcp | DHCP option rendering, fragment storage and runtime |
| dns | DNS validation, resolver interface, firewall and policy routing primitives |
| firewall | nftables table ownership, inventory and NAT rendering |
| routing | Isolated routing planning, execution, verification and recovery |
| platform | Linux capability discovery |
| lifecycle_lock | Nonblocking process-level file locking |
| profile_lifecycle | Managed UUID installation, activation and removal |
| provision_cli | Explicit administrative entry point |

The managed provisioning CLI and ProfileLifecycle are the recommended path
for new deployments. RouterManager.start/stop/restart and the
networkforge-router diagnostic CLI use the older name-based backend and do
not inherit the managed lifecycle safety guarantees.

## Managed lifecycle

```mermaid
flowchart TD
    A[Validate configuration] --> B[Install inactive profile]
    B --> C[Explicit start]
    C --> D[Verify ownership and LAN availability]
    D --> E[Activate UUID on configured interface]
    E --> F{Interface and IPv4 verified?}
    F -->|Yes| G[Active hotspot]
    F -->|No| H[Attempt managed activation rollback]
    G --> I[Explicit stop]
    I --> J[Remove inactive profile]
```

<div class="forge-diagram-legend">

**Diagram legend**

- Rectangles: lifecycle operations or resulting states.
- Diamond: runtime verification decision.
- Directed arrows: operation sequence.
- Yes / No branches: successful verification or rollback attempt.

</div>

Installation uses a deterministic UUID derived from router name and a dedicated
keyfile with an ownership marker. Password and profile files must be private.
Publication refuses replacement of existing files. Changing a profile requires
stopping and removing it first. Installation does not activate the hotspot.

Lifecycle operations use a private advisory lock in the profile directory.
The lock inode is retained to avoid competing locks on different inodes.
Activation checks existing active connections before requesting activation and
verifies the configured interface and IPv4 prefix afterward. Failed new
activation triggers a rollback attempt; a previously active profile is not
automatically stopped on verification failure.

## Boundaries and limitations

The lock only coordinates cooperating ProfileLifecycle callers. External
NetworkManager clients can race with inspection and activation. The legacy
backend and direct ProfileStore calls are not serialized by this lifecycle.
Rollback can fail and does not restore arbitrary external connections.
NetworkManager profile loading and field parsing require real-system testing.

The systemd oneshot unit records successful startup, not ongoing health.
NetworkManager shared IPv4 mode supplies DHCP, DNS forwarding and NAT;
actual client connectivity must be tested separately. The default route is
not proof of internet access. No VPN leak protection or WAN failover exists.

## Shared networking infrastructure

The common packages provide explicit primitives, not automatic router policy.
The ordinary router continues to use NetworkManager shared IPv4 mode. DNS
policy rules, isolated routing and nftables tables are available to callers
but are not automatically installed by ordinary hotspot activation.

Common packages must not import VPN implementation modules. Compatibility
modules preserve flat import paths. Router adapters compose the shared storage
and NetworkManager operations while preserving existing router UUIDs.

Kernel tests are opt-in using NETWORKFORGE_KERNEL_TESTS=1 and require root,
iproute2 and nftables. They use disposable network namespaces. Physical Wi-Fi
hotspot and client connectivity qualification remains a separate deployment test.

The packet-level NAT test uses three isolated namespaces and UDP round trips.
The separate NETWORKFORGE_NM_TESTS=1 opt-in exercises a temporary dummy
connection on a running NetworkManager host. Run it on a disposable test VM.
Use `bash deploy/install-dependencies.sh --check` to inspect common userspace
dependencies on Debian-family hosts. Installation is explicit via `--install`;
it may affect network management and should be performed from a local console.

## Python documentation

Forge CI checks Doxygen docstrings recursively under `src/networkforge`,
including the command-line component tests. Document declarations using
`"""! @brief`, include `@param` for each declared parameter (including
`self` and `cls`), and use `@return` for annotated value returns. The
interface-contract gate checks interface documentation independently.
