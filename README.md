# Zerodha Trailing Stop-Loss Tracker

Automated **portfolio tracking with trailing stop-losses** on top of the
Zerodha **Kite Connect** API. It watches your live holdings, trails a stop-loss
upward as each position gains, and alerts you when a stop is hit — so winners are
protected without watching the screen all day.

## Strategy

- Activates a trailing stop-loss once a holding is **up ≥ 3%**.
- Sets the initial stop **2% below the current price** (locking in ~1% gain).
- For every additional **+1%** move, the stop **trails upward** by 1%.
- **Excludes** instruments you don't want tracked (e.g. SGBs) via `excluded_stocks.csv`.
- Generates a **daily portfolio report** with each holding's current stop level.

## Architecture

| Module | Responsibility |
|--------|----------------|
| `tracker.py` | Entry point — pulls holdings, computes & trails stop-losses, builds the report |
| `kiteapp.py` | Thin wrapper around Kite Connect / Kite Ticker |
| `auth_service.py` | Resolves a valid access token (cached → cloud → fresh login) |
| `kite_login.py` | Unattended login (TOTP) to refresh the enctoken/access token |
| `kite_init.py` | One-time Kite session initialisation helper |
| `cloud_sync.py` | Syncs the daily access token to a Google Sheet (multi-machine setup) |
| `data_stream.py` | Live tick streaming via Kite Ticker |
| `notifications.py` | Telegram alerts |
| `gist_sync.py` | Optional token backup to a private GitHub Gist |

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env          # then fill in your Kite credentials
# (optional) add service_account.json at the project root for Google Sheets sync
python tracker.py
```

All credentials are read from environment variables (`.env`) — **nothing is hard-coded**.
See `.env.example` for every supported key.

## Configuration

- **Excluded instruments:** edit `excluded_stocks.csv` (column `Instrument`).
- **Optional integrations:** Google Sheets token sync, Telegram alerts, and GitHub-Gist
  token backup are all opt-in via the corresponding env vars.

## Tech

Python · Zerodha Kite Connect · pandas · pyOTP (TOTP) · Google Sheets API · Telegram Bot API

> ⚠️ Built for personal use and education. Trading involves risk; use at your own discretion.

## License

MIT — see [LICENSE](LICENSE).
