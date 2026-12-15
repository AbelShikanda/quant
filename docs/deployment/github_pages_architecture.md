# GitHub Pages Architecture

Phase 0 assessment. Current state: **nothing exists.** No `.github/` directory, no workflows, no
Pages configuration, no static site build, no deployable public artefact.

Remote: `origin → https://github.com/AbelShikanda/quant.git`, branch `main`, commit `f8b272a`.

---

## 1. What may be published, and what may never be

### Safe to publish
- Product overview, architecture diagrams, roadmap, screenshots (sanitised)
- Version metadata from `config/version.yaml` (version, build id, commit) — commit hash is already public
- Release notes / changelog
- Sanitised static report examples generated from **synthetic fixtures only**
- Public documentation (`docs/*.md` after review)
- The PWA shell itself (it is inert without the local backend)

### Never publish
| Item | Why | Current protection |
|---|---|---|
| `reports/*.sqlite` ledgers | trades, account login, PnL, incidents | `.gitignore` line 19 |
| `data/feedback/feedback.sqlite` + assets | private operator notes, screenshots | `.gitignore` line 17 |
| `data/dashboard/account.json` | MT5 demo login | `.gitignore` line 18 |
| `data/raw/macro/*`, `data/manual/wgc/*` | licensed/manual data | `.gitignore` lines 13, 29-33 |
| `.env*`, any key file | secrets | `.gitignore` lines 26-28 |
| `reports/parquet/*` | derived ledger data | `.gitignore` line 19 |
| Local absolute paths (`C:\Users\PRINT SHOP\…`) | machine identity | **not currently filtered** |

**Two findings that need action before the first deploy:**

1. `Gold Bot Dashboard.lnk` **is tracked in git** and embeds
   `C:\Users\PRINT SHOP\AppData\Roaming\MetaQuotes\…\open_dashboard.bat`. It is not a secret, but it
   must be excluded from the Pages build, and its replacement (the Quantment shortcut) should not be
   committed with an absolute path either.
2. `README.md`, `docs/*.md` contain absolute Windows paths and demo login references in examples
   (e.g. `--expected-login 106806652` in `goldbot-launch.ps1` and the launcher docs). The public
   build must run a redaction pass, not just a copy.

---

## 2. Repository/Pages prerequisites (must be verified, not assumed)

| Question | Status | How to check |
|---|---|---|
| Is the repo public? | **UNVERIFIED** | GitHub API `GET /repos/AbelShikanda/quant` → `private` |
| Is Pages enabled, and from which branch? | **UNVERIFIED** | `GET /repos/…/pages` |
| Is the plan eligible (Pages from a private repo may be a paid feature)? | **UNVERIFIED** | account plan |
| Org policy allowing Actions + Pages? | **UNVERIFIED** | Actions settings |
| Is `gh` CLI authenticated on this machine? | **UNVERIFIED** | `gh auth status` |

Until these are settled, the application must display **`PAGES: NOT CONFIGURED`** and must never show
an invented deployment status or URL.

---

## 3. Recommended publishing model

**Source of truth:** `main` (single publishing branch — this repo has only `main`).

**Two options, choose one:**

- **A. Actions-based Pages (recommended):** workflow builds `site/` and uploads it as a Pages
  artefact via `actions/upload-pages-artifact` + `actions/deploy-pages`. No `gh-pages` branch, no
  build output in git history, environment protection available.
- **B. Branch-based:** commit `site/` to a `gh-pages` branch. Simpler, but pollutes history and makes
  sanitisation harder to guarantee.

Take **A**.

**Static build toolchain:** a small stdlib-only Python script `tools/build_public_site.py` that:
1. reads `config/version.yaml` + `git rev-parse --short HEAD` for version stamps,
2. renders `docs/` markdown → HTML with a minimal converter (or pre-rendered HTML kept in
   `public/`), keeping the Quantment dark theme,
3. copies only an allowlisted set of files,
4. runs the redaction pass (absolute paths, logins, e-mail, IPs, `sk-`-style key patterns),
5. writes `site/index.html`, `site/version.json`, `site/architecture/…`, `site/changelog/…`,
   `site/reports/example-synthetic.html`.

No Node, no Jekyll dependency beyond GitHub's own runner, no paid services.

---

## 4. Workflow specification (`.github/workflows/github-pages.yml`)

```yaml
name: Quantment Pages
on:
  push:
    branches: [main]
    paths: ["docs/**", "public/**", "config/version.yaml", ".github/workflows/github-pages.yml",
            "tools/build_public_site.py", "README.md"]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - name: Install build deps
        run: python -m pip install --no-cache-dir pyyaml
      - name: Static/UI tests
        run: python -m pytest tests/test_public_site.py -q      # new, allowlist + redaction tests
      - name: Build public site
        run: python tools/build_public_site.py --out site
      - name: Validate output
        run: python tools/verify_public_site.py site            # size, links, required files
      - name: Secret and private-data scan
        run: python tools/scan_public_site.py site              # fails on patterns from §1
      - uses: actions/upload-pages-artifact@v3
        with: { path: site }
  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - id: deployment
        uses: actions/deploy-pages@v4
```

Notes:
- Least privilege: only `contents:read`, `pages:write`, `id-token:write`.
- No secrets needed. The build must succeed with **zero** repository secrets configured.
- `paths:` filter prevents a trading-code commit from republishing the marketing site.
- Concurrency prevent simultaneous deploys.
- The scan step is a hard gate, not a warning.

---

## 5. Project-site path handling

If Pages serves as `https://<user>.github.io/quant/`, every asset URL must be **relative**
(`./static/app.css`, not `/static/app.css`). The build script should:
- emit relative URLs only,
- write a `site/.nojekyll`,
- write `site/404.html`,
- verify no leading-slash `/static` or `/api` reference exists in the output (the public site has no
  backend, so any `/api` call in the published shell must be dead-code-eliminated or clearly
  labelled "requires local Quantment").

**The published PWA shell must not pretend to be the live app.** It should state, in the header,
`PUBLIC PREVIEW — LIVE DATA REQUIRES THE LOCAL QUANTMENT APPLICATION`.

---

## 6. Deployment visibility inside the application

Add a read-only adapter `goldbot/deployment.py` (new, non-trading) with three states:

| State | Condition | UI |
|---|---|---|
| `NOT_CONFIGURED` | no repo/token/branch config | show setup instructions, publish nothing |
| `CONFIGURED_UNVERIFIED` | config present, API unreachable | show config + `status unknown (last checked …)` |
| `VERIFIED` | GitHub API returned workflow runs | show run id, conclusion, commit, timestamp, URL |

Data sources, in order of preference:
1. `GET /repos/{owner}/{repo}/actions/workflows/github-pages.yml/runs?per_page=5` (needs a token with
   `actions:read`, stored **server-side** in env/OS credential store, never in the browser)
2. `GET /repos/{owner}/{repo}/pages` for the configured URL/status
3. Public unauthenticated metadata only if the repo is public.

Hard rule from §18.1: **never claim a deployment succeeded without a verified API result.** Cache the
result with a timestamp and show `last checked`.

---

## 7. Limitations to state plainly

- GitHub Pages is static: it cannot host the live dashboard, the intelligence service, research, or
  any control-plane endpoint.
- The public site cannot display real account data, and must not try.
- Pages availability depends on repo visibility and plan — **unverified in Phase 0**.
- A project page lives on a sub-path; absolute URLs break it.
- Published content is permanent in the git history of the build source; sanitisation must happen
  *before* upload, and anything accidentally committed must be treated as public.
- No secrets may ever be required for the build. If a token is needed for deployment visibility, it
  is a *runtime* secret of the local app, not a build input.

---

## 8. Phase 10 acceptance checklist

- [ ] `.github/workflows/github-pages.yml` present and passing
- [ ] `tools/build_public_site.py` + verifier + scanner, each unit-tested
- [ ] Allowlist-only copy; denylist scan fails the build on any ledger/env/local-path pattern
- [ ] `site/version.json` carries app version, build id, commit, build timestamp
- [ ] Pages enabled, environment protected, URL recorded in `config/version.yaml` (or a deployment
      config) **only after** a verified API response
- [ ] System Operations → Deployment panel shows real status or `NOT CONFIGURED`
- [ ] Public site states clearly that it is a preview without live data
- [ ] `git ls-files` audit proving no `.sqlite`, `.env`, `account.json`, macro data, or `.lnk`
      reaches the build
