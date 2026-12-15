# GoldBot launcher (one click)

Double-click `goldbot-launch.bat` to open the interactive launcher.

```
GoldBot launcher
1) Open read-only dashboard (http://127.0.0.1:8010/)
2) Run demo preflight (read-only; no order is sent)
3) Request demo order (explicit SEND DEMO ORDER required)
4) Exit
```

Option 1 serves the read-only dashboard on port `8010` if it is not already running, then opens the browser. The dashboard never connects to MT5 directly and cannot change scope.

Option 2 runs `demo-preflight` for the selected profile. Nothing is sent.

Option 3 first shows the same read-only preflight. If it is blocked, the order is **not** sent. If it is clean, the launcher asks you to type:

```text
SEND DEMO ORDER
```

Only then does it call `demo-send` with `--send` and the explicit confirmation.

## No `.mq5` file is required

The bot is Python and talks to MT5 through the `MetaTrader5` package. MT5 is the data source and the execution venue; it is not an MQL5 Expert Advisor and no chart has to be open, selected, or focused. The required MT5 settings are:

- Algo Trading toolbar button enabled (`terminal.trade_allowed=True`)
- Python trade API enabled (`terminal.tradeapi_disabled=False`)
- logged into a demo account (`account.trade_mode=0`)

The launcher is a convenience wrapper around the CLI; it is not a control surface for the dashboard and does not override risk exits.

## Dashboard

The dashboard reads the ledger read-only (never queries MT5 directly). It also exposes guarded
control-plane actions: Start/Stop Agent, Accept & Execute (explicit `SEND DEMO ORDER` phrase plus
server-side precondition; the guarded `demo-send` preflight remains authoritative), Decline, Kill
Switch, account settings, feedback, and the read-only Quant Intelligence panel. It cannot change
scope, risk defaults or profile/manifest files.

### Optional intelligence services (out-of-process)

None of these are required for the deterministic bot or dashboard:

```powershell
.\.venv\Scripts\python.exe -m goldbot.snapshot capture
.\.venv\Scripts\python.exe -m goldbot.intelligence serve
.\.venv\Scripts\python.exe -m goldbot.intelligence worker
.\.venv\Scripts\python.exe -m goldbot.prediction worker
.\.venv\Scripts\python.exe -m goldbot.policies list
.\.venv\Scripts\python.exe -m goldbot.research run --analysis feature_summary
```

### PWA and local checks

- Open `http://127.0.0.1:8010/` in Chrome/Edge and use **Install App** for the desktop PWA; see
  `docs/deployment/pwa_install.md` for offline behaviour and the phone HTTPS/token proxy.
- `python tools/build_public_site.py --out dist/pages` and
  `python tools/verify_public_site.py dist/pages` build/check the sanitized static preview.
- `python tools/drill_phase11.py` and `python tools/measure_phase11.py` run the local synthetic
  failure-independence drills and performance measurements; live MT5/reconnect/kill-switch drills
  remain owner-run promotion gates.
