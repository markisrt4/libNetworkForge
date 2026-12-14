# Local administration

For the restricted radio service and HTTPS deployment use the [management guide](internet-management.md). The standalone status example below omits Wi-Fi management.

The administration service supports initial local credential enrollment, HTTPS
sign-in, read-only appliance status and sign-out. A technician must prepare the
LAN and provision a certificate trusted by customer devices. The HTTP
discovery site remains informational and never submits a password.

## Enroll and run

From `products/impact-vpn`, use a privileged provisioning account to create
a directory owned by the dedicated unprivileged service account, mode 0700.
As that service account, initialize the credential using a unique password
entered at the terminal. The initializer preserves existing credentials.

```sh
PYTHONPATH=../.. python3 -m backend.credentials /var/lib/impact-vpn/admin.credential
```

Configure these service environment variables:

| Setting | Example |
| --- | --- |
| `IMPACT_CREDENTIAL_FILE` | `/var/lib/impact-vpn/admin.credential` |
| `IMPACT_ORIGIN` | `https://impact.home.arpa` |
| `IMPACT_LAN` | `192.168.50.0/24` |

Serve static assets and `/api/v1/` on the same trusted HTTPS origin. Use a
maintained WSGI server with `backend.application:create_application()`,
running from `products/impact-vpn`. Run one worker because session and rate
limit state live in process. For example, a development-only, direct LAN API
listener can be started with an installed Gunicorn and a trusted certificate:

```sh
# Use https://impact.home.arpa:8443 for IMPACT_ORIGIN in this example.
PYTHONPATH=../.. gunicorn --workers 1 --threads 4 --bind 192.168.50.1:8443 \
    --certfile "$tls_certificate" --keyfile "$tls_private_key" \
    'backend.application:create_application()'
```

The WSGI listener serves only the API. In an appliance deployment, serve the
static site through the same HTTPS origin. If a reverse proxy terminates TLS,
it must supply trustworthy LAN peer and scheme metadata. Restrict backend
access to that proxy and overwrite incoming forwarding headers. Restrict WAN
ingress separately at the firewall. Arrange service startup after the LAN
address exists and verify recovery when it disappears and returns.

## Session behavior

- Login and logout require the exact configured HTTPS Origin. Login accepts
  a bounded JSON password body. There is no cross-origin API support.
- Sessions use random identifiers and Secure, HttpOnly, SameSite=Strict cookies.
  They expire after 15 minutes. Service restart invalidates every session.
- Login uses a five-attempt, 60-second global limit to bound scrypt work. Local
  clients share this limit.
- Credential storage contains a salt and scrypt digest. Restrict file and
  directory access to the service account. For console recovery, keep service
  access local, stop the service, archive the old credential file under the same
  protection, create a fresh credential, and restart the service. Restore the
  archived file if new credential provisioning fails.
- The default status provider reports unknown. Attach an adapter using the
  verified managed VPN runtime before exposing any protection action.

The default service has no mutation endpoints. The dedicated deployment
enables the restricted Wi-Fi API with IMPACT_MANAGEMENT=yes. It uses a
root-owned credential delivered to the worker via systemd LoadCredential.
There are no VPN control operations.
