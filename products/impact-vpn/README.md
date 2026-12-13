# Impact VPN

See [Get online](documentation/get-online.md) and the [HTTPS installation, API and hardware acceptance guide](documentation/internet-management.md).

Impact VPN is a portable VPN appliance product built on libNetworkForge. Product branding and customer workflows belong here; reusable networking and VPN mechanisms belong in the library.

## Run the full simulation on Termux

From the repository root, run

```bash
pkg install python
bash products/impact-vpn/simulate.sh
```

Open the printed **http://127.0.0.1** address including its port in Android Chrome.
The launcher picks a free port. Pass `--port 8081` for a fixed address.
Keep Termux running. Ctrl+C stops the server and resets all simulated profiles.

1. Choose **Get online**. Use **demo-pass** for both the demo sign-in and secured Wi-Fi. Never type a real password.
2. Join Garden Studio or Reading Room. Try Cancel or a different password of eight or more characters to exercise rollback. Test hidden, saved, disconnected and forgotten networks.
3. Try Hotel Lobby and use **Demo controls → Complete hotel sign-in**. Choose No Internet and plug or unplug a virtual cable from the same menu.
4. Return to the dashboard. Try Impact VPN, My Home and its cameras, My Work and VPN information. Open simulated status to check how connectivity affects the protection display.

The same product pages, job controller, association lifecycle and status policy run against an in-memory device. Demo sign-in is a per-tab timer. The browser sends a sample outcome instead of the password. Only the simulator serves these controls, and its HTTP listener binds exclusively to IPv4 loopback. This exercises no real VPN, Android radio, authentication service or firewall. No root, certificates, Cloudflare, Node or third-party Python packages are required. The ordinary static HTTP preview still has administration disabled.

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

## Test before deployment

From the repository root, run the offline smoke checks with Bash and Python
3.11 or later:

```sh
bash ci/test_impact_vpn.sh
```

The smoke run checks the Python backend and runs only the portal's read-only
deployment plan. JavaScript checks run when Node.js 18 or newer is installed.
The runner reports an explicit skip if Node.js is missing or too old.
Smoke mode does not contact the network or install dependencies.

On a development machine with Node.js 18 or newer and working access to
GitHub release assets, provision the quality environment and run the full gates:

```sh
bash ci/setup_quality_env.sh && bash ci/test_impact_vpn.sh full
```

If the environment is already provisioned, run the full command directly.
Full mode checks the branch-pinned Forge CI version and Node.js before
starting. When another branch uses a different Forge CI release, rerun
`bash ci/setup_quality_env.sh` from the branch you want to test.
A bootstrap download failure stops the combined command before any quality
gate runs. Full mode uses the installed toolchain and does not bootstrap it.
Use the offline smoke result as a development checkpoint. Record a skipped
JavaScript check separately from a pass.
