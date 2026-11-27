# libNetworkForge

Reusable Linux network management library targeting Libre Computer Renegade (ROC-RK3328-CC).

Imported from OpenRoadCode's portable_router branch. The initial backend controls an existing NetworkManager hotspot and discovers Linux interfaces. WAN default-route detection is not proof of internet access.

## Development

Run `bash ci/setup_quality_env.sh` and `bash ci/dev_check.sh`. Standard tests must not modify host networking.

## Hardware

Use Debian or Ubuntu ARM64 with NetworkManager, iproute2, iw and ethtool. Run `networkforge-probe` after installing the package to identify actual interface names before editing config/renegade.toml. Provision an AP separately; do not apply network changes over the interface carrying your SSH connection.

The Renegade profile is a template. VPN, failover and automatic provisioning are not yet implemented.
