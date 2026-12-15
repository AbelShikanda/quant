# PWA Architecture & Feasibility

Phase 0 assessment. Verdict up front: **a genuinely installable PWA is feasible on the desktop
without TLS; it is blocked on a phone until a trusted HTTPS path exists.** Everything else is
ordinary work.

---

## 1. What exists today (confirmed)

| Requirement | Status |
|---|---|
| Web App Manifest | **absent** — no `/manifest.webmanifest` route |
| Service worker | **absent** — no `/sw.js`, no registration |
| Icons | **absent** — `/favicon.ico` returns `204 No Content` (`live_dashboard.py:2385`) |
| Standalone display / theme colour | **absent** |
| Static assets | **absent** — CSS/JS are inline strings in `live_dashboard_ui.py` |
| Versioned assets | **absent** |
| Update notification | **absent** |
| Offline shell | **absent** |
| HTTPS | **absent** — plain HTTP on `127.0.0.1:8010` |
| Auth | **absent** |

Relevant headers (`live_dashboard.py:2934-2962`):
`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and

```
Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline';
                         script-src 'unsafe-inline'; connect-src 'self';
                         img-src 'self'; frame-ancestors 'none'
```

`Cache-Control: no-store` on the HTML is correct and should stay; it is the *assets* that must become
cacheable and versioned.

---

## 2. The three hard constraints

### C1 — Service workers require a secure context

- `http://127.0.0.1:8010` **is** a secure context (localhost exception) → SW + install work on the
  desktop, unchanged, no certificates. **This is the only zero-friction path and it is enough for
  requirement §15.1 as long as "mobile" means a tablet/laptop on the same machine.**
- `http://192.168.x.y:8010` on a phone is **not** a secure context → `navigator.serviceWorker`
  is undefined → no SW, no offline, no reliable install. Bookmarks-only ("Add to Home Screen" on iOS)
  would still work but would not satisfy §15.1/§15.3.

Options for phone install, ranked:

| Option | Cost | Risk | Verdict |
|---|---|---|---|
| A. Trusted local CA (mkcert-style) + cert installed on the phone + HTTPS reverse proxy | free | phone must trust a local CA; cert rotation | **recommended** if phone install is required |
| B. Self-signed cert without CA trust | free | SW blocked (untrusted cert) unless user bypasses; fragile | reject |
| C. Public tunnel (cloudflared/ngrok) | free tier exists | exposes the control plane publicly; ToS; unacceptable by default | reject for v1 |
| D. Fix loopback-only + token, then serve over an existing HTTPS host | free | needs a host; still exposes dashboard | defer |

The current server **cannot** do any of these: `_validate_host` hard-rejects non-loopback hosts.

### C2 — CSP must change (narrowly)

Required additions, nothing more:

```
manifest-src 'self';
script-src 'self' 'unsafe-inline';      /* keep inline during migration, drop later */
worker-src 'self';
```

`connect-src 'self'` already allows the SSE and JSON endpoints. `img-src 'self'` already allows icons
served by the app.

### C3 — Assets must exist and be versioned

A service worker that caches an inline HTML document gives no safe invalidation story. The static
extraction described in `proposed_information_architecture.md §4` (content-hashed
`/static/app.<hash>.css|js`) is a **prerequisite**, not an optimisation.

---

## 3. Proposed PWA design

### 3.1 Manifest (`/manifest.webmanifest`)

```json
{
  "name": "Quantment",
  "short_name": "Quantment",
  "description": "Quantamental XAUUSD intelligence desk (demo)",
  "id": "/?app=quantment",
  "start_url": "/?source=pwa",
  "scope": "/",
  "display": "standalone",
  "display_override": ["window-controls-overlay", "standalone", "minimal-ui"],
  "orientation": "any",
  "background_color": "#000000",
  "theme_color": "#0a0a0a",
  "categories": ["finance", "productivity"],
  "icons": [
    {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    {"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}
  ]
}
```

`name`/`short_name` must match the desktop identity (§8) and must be sourced from the single version
registry where possible, not duplicated by hand.

### 3.2 Service worker (`/sw.js`, scope `/`)

- **Precache (small, static only):** app shell CSS/JS, icons, offline page, font-free styles.
- **Never precache or cache:** `/api/state`, `/api/stream`, `/api/feedback*`, `/api/agent/*`,
  `/feedback/assets/*`, `/health`. The state payload contains `account_login`, `expected_login`,
  `account_settings`, positions and PnL — caching it would leave account data in browser storage.
- **Strategy:**
  - navigations → network-first, fall back to cached shell + explicit `OFFLINE — cached shell` banner
  - `/static/*` → cache-first, immutable (hashed names)
  - API → network-only; on failure return a typed `{"status":"offline"}` stub so the UI can render
    `STALE/OFFLINE` instead of pretending success
- **Activation:** `skipWaiting()` only after the user confirms an update toast; `clients.claim()`
  after activation; old caches deleted by prefix + current build hash.
- **Version key:** cache name `quantment-shell-<application_version>-<build_hash>` derived from
  `config/version.yaml` + git commit, so a version bump invalidates deterministically.
- **Update notification:** the page compares `version` from the last state with the running asset
  version and shows "New version available — Reload".

### 3.3 Routes to add to the existing stdlib server

| Route | Content | Notes |
|---|---|---|
| `/manifest.webmanifest` | JSON | `Content-Type: application/manifest+json` |
| `/sw.js` | JS | served at root for scope `/`; `Cache-Control: no-cache` so updates are seen |
| `/static/<name>` | hashed assets | `Cache-Control: public, max-age=31536000, immutable`; strict path validation (reuse the `feedback.asset_path` containment pattern) |
| `/offline` | fallback page | static, no data |

All must keep loopback-only binding and the same-origin rule.

### 3.4 Offline behaviour contract

| Situation | UI must show |
|---|---|
| App opened offline | shell + `OFFLINE` banner; last *rendered* values dimmed and stamped as of the last successful update |
| Market data stale | `STALE` chip with the ledger write time, never "live" |
| Action attempted offline | button disabled with `OFFLINE — cannot send`; no optimistic success |
| AI unavailable while offline | `AI INTELLIGENCE UNAVAILABLE — DETERMINISTIC ENGINE OPERATIONAL` (per §12) |
| Version mismatch after update | update toast, never a silent swap |

**Do not** cache account identifiers. **Do not** present cached prices as current.

---

## 4. LAN access (if it is introduced at all)

Today: bind is loopback-only, host validation rejects everything else, and POSTs are protected only
by an `Origin`/`Host` equality check. That is an acceptable local-same-origin model and an
unacceptable network model.

Minimum bar before any LAN exposure:

1. Explicit opt-in flag (`--host 0.0.0.0` must not become the default; today it raises).
2. A shared secret token (generated at first run, stored masked), required on **every** route,
   including SSE and `/health`.
3. HTTPS with a trusted cert (see C1) — never plain HTTP on a LAN.
4. CSRF: token in a header, not a cookie; `Origin` allowlist instead of equality.
5. Rate limiting and bounded request sizes on the control-plane POSTs.
6. Control-plane endpoints (`agent/*`, `kill-switch`, `close-position`, `shutdown`) disabled by
   default over LAN, or gated behind a second confirmation bound to the current session.
7. MT5 is never reachable from the network — it already isn't (the dashboard doesn't speak MT5;
   the agent does, locally).

PWA installability does not require any of this on the desktop. Treat LAN mode as its own reviewed
phase, not a side effect of PWA work.

---

## 5. What the PWA must never become

- Not a second trading engine.
- Not an autonomous controller (no background sync that triggers orders).
- Not an offline order queue.
- Not a place where AI can approve anything.

The PWA is an **observation and control interface for the local system**, exactly as defined in §15.3.

---

## 6. Deliverables checklist for Phase 9

- [ ] `/manifest.webmanifest` + icons (192, 512, maskable, svg, ico)
- [ ] `/sw.js` with the caching rules above + update flow
- [ ] `/static/<hash>` route with containment validation and immutable caching
- [ ] CSS/JS extracted from Python strings
- [ ] CSP updated exactly as C2
- [ ] `theme-color`, `apple-mobile-web-app-*`, `viewport-fit=cover`, safe-area padding
- [ ] Offline page + `OFFLINE` / `STALE` state primitives
- [ ] Update-available toast tied to `config/version.yaml`
- [ ] Install-prompt affordance (only when `beforeinstallprompt` fires — never fake it)
- [ ] Mobile navigation and layouts (see IA §7)
- [ ] Lighthouse PWA audit recorded; SW verified in DevTools → Application
- [ ] Explicit statement in the UI of which data is cached and how old it is
