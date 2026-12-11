# Impact VPN

Impact VPN is a portable VPN appliance product built on libNetworkForge. Product branding and customer workflows belong here; reusable networking and VPN mechanisms belong in the library.

## Customer experience

1. Plug in the appliance.
2. Join its uniquely secured Wi-Fi network using the supplied QR code.
3. Open the local portal and complete guided setup.
4. Connect to the internet and enable protection.

The home screen answers three questions: Is internet available? Am I protected? What do I need to do next? Show one primary action appropriate to the current state. Use plain language, accessible controls, and mobile-first layouts. Never require customers to enter IP addresses, routes, DNS servers, or WireGuard keys in the normal managed-service workflow. Advanced settings are separate and optional.

## Safety requirements

Protection status must derive from verified backend state, never a UI toggle alone. Distinguish offline, connecting, protected, blocked, unprotected and unknown states. Default to blocking internet traffic when required VPN protection fails; any bypass must be explicit. Keep local recovery available. Require authenticated administration, secure transport for credentials and configuration, CSRF protection, and LAN-only management by default. Never expose secrets in logs or status responses. Use unique initial credentials and transactional configuration with rollback.

## Initial implementation

- Offline-capable static landing page with no external assets.
- Local DNS name `impact.vpn` for discovery during prototyping, with `impact.home.arpa` and gateway-address fallback. HTTP prototype is informational only; authenticated production management requires trusted HTTPS or another securely authenticated transport.
- Ethernet uplink and Wi-Fi access point on initial Renegade hardware; Wi-Fi uplink requires verified hardware support.
- Integrate existing libNetworkForge lifecycle, WireGuard and firewall capabilities rather than duplicating them. Audit availability on the base branch before integration.
- Managed provider enrollment is a future service integration; advanced bring-your-own VPN configuration remains separate.
- Validate onboarding, failure states, DNS, authentication, recovery, and mobile accessibility before release. Run Forge CI under the established maintainer execution policy.

See the [status API integration contract](documentation/status-api.md) for
dashboard responses, security boundaries and managed VPN dependencies.

See [local administration](documentation/local-administration.md) for
credential enrollment and authenticated status service configuration.
