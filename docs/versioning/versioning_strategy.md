# Versioning Strategy

Phase 0 design output. Today there is **exactly one version number** in the entire system:
`__version__ = "0.1.0"` in `goldbot/__init__.py:3`, mirrored in `pyproject.toml:7`
(`version = "0.1.0"`), and it is **not displayed anywhere** in the UI, reports, or API responses.
There is no build id, no commit stamp, no schema version, no policy version, no prompt version.

That must change before any intelligence/prediction/research artefact is persisted, because the brief
requires every decision, assessment, prediction and experiment to record the versions it was produced
under.

---

## 1. Semantic versioning rules

`MAJOR.MINOR.PATCH`

| Bump | Meaning here |
|---|---|
| **MAJOR** | Breaking change to an API contract, database schema that cannot auto-migrate, manifest/feature-schema incompatibility, or a change to what a stored artefact means |
| **MINOR** | New backward-compatible capability: a new service, a new page, a new endpoint, a new optional field |
| **PATCH** | Bug fix, performance improvement, copy/visual correction, dependency pin update with no behaviour change |

Pre-release / build metadata: `1.2.0-rc.1`, and `+<build>` is **reserved for build metadata** and
must never influence precedence.

**The deterministic trading behaviour version is not the application version.** A UI release that
bumps `1.1.0 → 1.2.0` must not imply the strategy changed. That is why the registry below separates
them.

Current starting point: application **0.1.0**. The first release that ships the evolution foundation
(Phase 1) should be **1.0.0** only if the team is willing to declare the existing contracts stable;
otherwise **0.2.0** is the honest bump (backward-compatible additions). Recommendation: **0.2.0** —
nothing about the existing contracts is being frozen as "1.0 stable" yet.

---

## 2. Version registry — `config/version.yaml` (single source of truth)

```yaml
# Quantment version registry. Single source of truth.
# Nothing may hard-code a version that appears here.
application: "0.2.0"          # semver, user-visible
api: "v1"                     # URL contract (/api/v1)
manifest: 1                   # config/scope.gold.v1.yaml -> manifest_version
scope: "gold.v1"
feature_schema: 1             # snapshot feature layout
intelligence_schema: 0        # 0 = not implemented yet
prediction_schema: 0
calibration: null             # e.g. "gold.v1.overseer@2026-11-20"
research_schema: 0
policy: "baseline-1"          # active adaptive policy id (see policy registry)
policy_schema: 0
database_schema: 1            # trading ledger schema version (config/storage.schema.sql)
intelligence_database_schema: 0
prompt: null                  # e.g. "macro.v1"
models:                       # filled from the gateway registry, never guessed
  macro: null
  regime: null
  prediction: null
frontend_build: null          # content hash of the assembled static bundle
build:
  id: null                    # e.g. "20261215T1347Z-f8b272a"
  timestamp_utc: null
  commit: null                # git short sha
pages:
  url: null                   # set ONLY after a verified GitHub API response
  last_verified_utc: null
```

Rules:
1. **No duplication.** `goldbot/__init__.py::__version__` must be *read from* this file (or generated
   from it) so `pyproject.toml` and runtime agree. Add a test asserting they match.
2. `null` means **not applicable / not yet implemented** — it must render as `—` or `NOT CONFIGURED`,
   never as `0.0.0` or a plausible-looking guess.
3. The build script stamps `build.*` and `frontend_build` at package time; it must not be hand-edited
   in commits.
4. `DNA`-style compatibility checks read this file, not scattered constants.

---

## 3. Where each version must appear

| Version | Stored in records | Shown in UI | In `/api/v1/system/versions` | In static reports | In audit rows |
|---|---|---|---|---|---|
| application | every run/assessment header | header, footer, Operations | yes | yes (footer) | yes |
| build id + commit | every run/assessment header | header tooltip, Operations | yes | yes | yes |
| api | request/response envelope | Operations | yes | — | — |
| manifest + scope | already in `strategy_runs.manifest_hash`, `snapshots.scope_id/scope_version` | Live (chip), Operations | yes | yes | yes |
| feature_schema | snapshot row (new column or JSON key) | tooltip | yes | yes | yes |
| database_schema | DB metadata table (new) | Operations | yes | — | — |
| intelligence_schema | assessment row | Intelligence page | yes | — | yes |
| prediction_schema + calibration | prediction row | Predictions page | yes | — | yes |
| policy + policy_schema | policy registry + decision row | Policies page, Live (active policy) | yes | yes | yes |
| prompt + model ids | assessment/prediction row | AI page, panel footers | yes | — | yes |
| research_schema | experiment row | Research page | yes | — | yes |
| frontend_build | served asset name, `version.json` | Operations | yes | yes | — |
| pages deployment | deployment table | Operations → Deployment | yes | yes | yes |

---

## 4. Compatibility rules (enforced, not documented-only)

| Rule | Consequence of violation |
|---|---|
| A policy may load only if `policy_schema` and `feature_schema` match the running app | refuse to activate; log `INCOMPATIBLE_POLICY`; keep current policy |
| A prediction may be consumed only if its `snapshot_id` + `feature_schema` + `prediction_schema` match | mark `INCOMPATIBLE_PREDICTION`, show `UNAVAILABLE`, never silently reuse |
| A model/policy bundle is promoted or rolled back **atomically** | rollback restores the whole bundle, not one file |
| A stored assessment older than its `expires_at_utc` is never rendered as current | render `STALE` |
| An unknown `api` major version is rejected with `415/409`, not coerced | — |
| Manifest hash mismatch between run and decision is a hard error (already true) | existing behaviour preserved |

---

## 5. Rollout

| Phase | Version work |
|---|---|
| 1 | Create `config/version.yaml`; make `__version__` read it; add `/api/v1/system/versions`; add `version` + `build` to `/api/state` (additive only); render in header + Operations |
| 2 | Add `feature_schema` to snapshot rows |
| 3–4 | Add `intelligence_schema`, `prediction_schema`, `calibration`, `prompt`, `model ids` to the new DB |
| 5 | Introduce `policy` + `policy_schema` registry with atomic activation |
| 6 | `research_schema`; every experiment row stamped with app/manifest/policy/feature versions |
| 7 | Promotion/rollback audit rows reference the full bundle version tuple |
| 9 | `frontend_build` content hash in asset names and cache keys |
| 10 | `pages` block, written only from a verified API result |

**Do not** retro-stamp historical ledger rows with new version fields. Historical rows stay exactly
as written; absence of a version is itself the honest record (`null` / not recorded).
