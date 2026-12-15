# Database Inventory

Phase 0 reconnaissance. Live row counts read read-only on 2026-12-15. Schema source of truth:
`config/storage.schema.sql` (191 lines, version 1 — there is no `schema_version` table and no
migration system).

---

## 1. Physical stores

| Store | Path | Size | Format | Writer | Ignored by git |
|---|---|---|---|---|---|
| Execution ledger (live) | `reports/demo.execution.ledger.sqlite` (+`-wal`,`-shm`,`-journal`) | 13,004,800 B | SQLite WAL | agent process only | yes |
| Agent scratch ledger | `reports/agent.ledger.sqlite` | 155,648 B | SQLite WAL | agent process | yes |
| Paper / backtest ledgers | `reports/*.ledger.sqlite` (≈15 files) | varies | SQLite WAL | `paper` / tests | yes |
| Feedback store | `data/feedback/feedback.sqlite` | 57,344 B | SQLite WAL | dashboard only | yes |
| Feedback screenshots | `data/feedback/assets/*` (png/jpg/gif/webp, ≤5 MB) | — | files | dashboard only | yes |
| Analytical exports | `reports/parquet/*.parquet` (11 files) | — | Parquet | CLI `parquet` command | yes |
| Runtime settings | `data/dashboard/account.json` | ~120 B | JSON | dashboard only | yes (`data/dashboard/`) |
| Backups | `reports/backups/demo.execution.ledger-*.sqlite` | — | SQLite copies | CLI `backup` | yes |
| Manual macro input | `data/manual/wgc/*.xlsx` | — | XLSX | **human** | yes (`data/manual/**/*.xlsx`) |
| Macro inputs | `data/raw/macro/*.csv|.zip|.xlsx` | — | CSV/ZIP/XLSX | `refresh-macro` / human | yes (`data/raw/`) |
| Kill-switch flag | `reports/kill-switch.halt` | — | empty file | kill switch | yes (`reports/`) |

**There is no PostgreSQL, no vector DB, no Redis, no object store.** Matches AGENTS.md §6.

---

## 2. Execution ledger schema (`config/storage.schema.sql`)

Live counts from `demo.execution.ledger.sqlite`:

| Table | Rows | Purpose | Key columns |
|---|---|---|---|
| `scope_versions` | 0 | manifest history | `scope_id, scope_version, manifest_hash, manifest_json` UNIQUE trio |
| `snapshots` | 775 | one row per decision-time market view | `snapshot_id` UNIQUE, `market_json`, `fundamentals_json`, `technicals_json`, `fusion_json`, `overseer_json`, `source_versions_json`, `data_quality_json` |
| `decisions` | 775 | typed decision record | `decision_id` UNIQUE, `side`, `confidence`, `entry_score`, `overseer_verdict`, `veto_reasons_json`, `exit_plan_json`, FK → `snapshots.snapshot_id` |
| `strategy_decisions` | 775 | full payload (superset, used by dashboard) | `decision_id` PK, `as_of_utc`, `payload_json` |
| `strategy_runs` | 56 | run lifecycle + summary | `run_id` PK, `manifest_hash`, `summary_json`, `finished_at_utc` |
| `orders` | 1 | broker order intents/results | `order_id` UNIQUE, `idempotency_key` UNIQUE, `raw_request_json`, `raw_response_json`, `state` |
| `fills` | 1 | broker deals | `fill_id` UNIQUE, `commission`, `swap`, `slippage_points`, FK → `orders` |
| `positions` | 5 | open + closed positions | `position_id` UNIQUE, `realized_pnl`, `mae`, `mfe`, `close_reason` |
| `logs` | 315 | structured events | `level, component, event_type, correlation_id, payload_json` |
| `incidents` | 4 | incidents | `incident_id` UNIQUE, `severity, category, action_taken` |
| `macro_observations` | 0 | declared point-in-time macro series | `series_id, knowledge_time_utc, value, source_id, vintage` |
| `chart_bars` | 2,273 | M15 candles written by the agent | PK (`scope_id`,`timeframe`,`bar_time_utc`) |

Indexes: `snapshots(captured_at_utc)`, `decisions(decided_at_utc)`, `orders(submitted_at_utc)`,
`fills(filled_at_utc)`, `positions(open_time_utc)`, `logs(logged_at_utc)`,
`incidents(opened_at_utc)`, `macro_observations(series_id, knowledge_time_utc)`,
`chart_bars(timeframe, bar_time_utc)`, `strategy_decisions(as_of_utc)`.

Notes that matter for the evolution:

- `PRAGMA journal_mode = WAL` and `PRAGMA foreign_keys = ON` are in the schema script; WAL is
  confirmed on every ledger. `foreign_keys` is a per-connection pragma and reads `0` from an
  arbitrary read-only handle (observed) — FK enforcement therefore depends on the writer's connection,
  which `data.SQLiteStore` owns.
- There is **no** migration version table. The schema is `CREATE TABLE IF NOT EXISTS` only.
- Single writer is enforced by `ledger.Ledger` via `*.writer.lock` containing `{pid, host, created_at_utc}`
  (`ledger.py:94-146`), with stale-lock recovery when the owner pid is gone.
- The dashboard opens the ledger `mode=ro` + `PRAGMA query_only=ON` per request and is tested to not
  alter ledger bytes (`tests/test_live_dashboard.py:370`).

---

## 3. Feedback schema (`goldbot/feedback.py:85-103`)

```
feedback(
  id INTEGER PK AUTOINCREMENT,
  type TEXT,            -- bug | improvement | feature | task | question
  severity TEXT,        -- critical | high | medium | low
  title TEXT,           -- ≤300 chars, required
  description TEXT,     -- ≤20,000 chars each
  steps TEXT, expected TEXT, actual TEXT, recommended TEXT,
  status TEXT,          -- new | accepted | needs_info | duplicate | wont_fix | not_a_bug | done
  attachments TEXT,     -- JSON array of asset filenames (≤20)
  created_at TEXT, updated_at TEXT
)
```

Live: **41 rows**. WAL. Separate from the ledger by construction and by path constant.
No migration mechanism; table created with `IF NOT EXISTS` on every connect.

---

## 4. Parquet / DuckDB

`reports/parquet/`: `chart_bars, decisions, fills, incidents, logs, macro_observations, orders,
positions, snapshots, strategy_decisions, strategy_runs` — all 11 ledger tables exported.
`goldbot/parquet_export.py` writes them; `data.DuckDBBarStore` (`data.py:334`) queries Parquet via
DuckDB. There is no scheduled export; it is a CLI action.

---

## 5. Macro input inventory (`data/raw/macro/`)

`ALFRED_DTWEXBGS.csv`, `COT.csv`, `COT.zip`, `COT_2023.zip`, `COT_2024.zip`, `COT_2025.zip`,
`DFII10.csv`, `DTWEXBGS.csv`, `GLD.xlsx`, `GLD.xlsx.tmp`, `GVZ.csv`, `T10YIE.csv`,
`TREASURY_REAL_YIELD.csv`.

Hygiene observation: **`GLD.xlsx.tmp` is a leftover partial download** — an atomic-write bug or an
interrupted refresh. Not harmful (the loader reads `GLD.xlsx`), but it should be reported, not
silently cleaned, until the writer is identified.

---

## 6. What the evolution must add (and must not disturb)

| Need | Recommended store | Constraint |
|---|---|---|
| Market snapshots (multi-timeframe, multi-source) | new SQLite DB `data/intelligence/intelligence.sqlite` | never inside the trading ledger |
| AI assessments + predictions (immutable history) | same new SQLite DB, append-only tables | immutable rows, versioned schema |
| Model/provider registry, usage counters | same new SQLite DB | secrets **not** here (env/keyring/masked refs only) |
| Research hypotheses / experiments / results | same new SQLite DB + Parquet for datasets | experiment artefacts under `reports/research/<id>/` |
| Adaptive policy registry + audit | same new SQLite DB, atomic activation | protected keys rejected at write time |
| Configuration audit (AI toggles, versions) | same new SQLite DB | never stores raw API keys |
| Version registry | `config/version.yaml` (single source) | mirrored into DB + UI |

Hard rules: a **single writer per database**, UTC timestamps, foreign keys on, indexes on every
time-ordered column, and a **backup before first migration** of the existing ledger
(`goldbot.backup` already exists). The evolution never rewrites `reports/demo.execution.ledger.sqlite`
schema.
