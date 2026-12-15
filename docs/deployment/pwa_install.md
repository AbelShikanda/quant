# Quantment PWA — install & local HTTPS

Status: desktop loopback install is **mechanically supported** (manifest, service
worker, icons, offline page, CSP). Phone access over HTTPS is **conditional**:
it requires a certificate trusted by the phone and the optional token proxy. Do
not expose the dashboard through a public tunnel.

## What the PWA does and does not cache

- Pre-caches only: `/offline.html`, `/manifest.webmanifest`, and the PNG icons.
- Never caches: `/`, `/feedback`, `/health`, `/api/*`, SSE streams, feedback
  attachments, account state, positions, P&L, decisions or AI output.
- Navigation is network-first. If the local server is down, the installed app
  shows a static offline page that explicitly states no cached trading data is
  being shown.

## Desktop install (validated path)

1. Start the dashboard on loopback only: `goldbot-launch.bat` (defaults to
   `http://127.0.0.1:8010`).
2. Open Chrome or Edge at `http://127.0.0.1:8010/`.
   Browsers treat loopback as a secure context, so the service worker is allowed
   without TLS.
3. Use the **Install App** button when it appears (or the browser's install
   icon). The app starts at `/` in standalone mode.
4. Verify offline behaviour by stopping the dashboard and reloading: the offline
   page must appear; no prices, balances, positions or AI claims may appear.

The dashboard server refuses non-loopback bind addresses (`_validate_host`).
This is intentional and must not be relaxed.

## Phone install over local HTTPS (conditional, security-gated)

A phone is not a loopback device: service workers and installability require
HTTPS, and the phone must trust the issuing certificate. The dashboard has no
end-user identity system, so direct LAN exposure is unsafe.

Use the optional token proxy:

1. Create a local CA/certificate (free tools, e.g. `mkcert`) and install the CA
   on the phone. Keep the key private.
2. Generate a long random token (at least 24 characters), set it only in the
   shell that starts the proxy:
   `set QUANTMENT_PWA_TOKEN=<long-random-token>`
3. Start the proxy on the LAN interface with both explicit gates:
   `python -m goldbot.pwa_proxy --cert cert.pem --key key.pem --listen 0.0.0.0 --port 8443 --allow-lan`
   The proxy refuses LAN binding without `--allow-lan` **and** a long token.
4. Open `https://<desktop-lan-ip>:8443/?token=<token>` once. The proxy sets an
   `HttpOnly; Secure; SameSite=Strict` cookie and redirects without the token in
   the URL.
5. Install from the browser menu. Treat the token like a password; rotate it by
   restarting the proxy with a new value.

Limits and honest warnings:

- The token is a shared secret, not per-user authentication or auditing.
- Use only a trusted local network and devices you control. Public tunnels,
  port-forwarding and untrusted Wi-Fi are out of scope.
- The upstream dashboard must stay on `127.0.0.1:8010`; the proxy is the only
  network-facing listener.
- If the certificate is not trusted by the phone, the browser refuses the
  service worker. There is no bypass in this app.
- Kill switch, order authorization and risk exits remain guarded CLI actions;
  the PWA does not add any new execution authority.

## Verification evidence

- `tests/test_pwa.py`: manifest shape, real PNG dimensions, offline honesty,
  shell CSP, static endpoints, sensitive-path exclusions, worker registration.
- `tests/test_pwa_proxy.py`: loopback/LAN bind policy, token checks, upstream
  loopback constraint, no execution authority in the proxy.
- Manual desktop install/offline drill: **HUMAN_JUDGMENT** until the operator
  records it; it is not claimed as automatically validated.
