# TradeBot0 Privacy Policy

**Effective date:** 2026-12-04  
**Developer / Publisher:** will095614  
**Repository & Contact:** https://github.com/will095614/TradeBot0 | https://github.com/will095614/TradeBot0/issues

TradeBot0 is a local simulated trading app for ETH/USD. It runs on your own device with virtual funds only. There are no user accounts, no sign-ins, no analytics SDKs, no ad networks, and no crash-reporting telemetry.

## 1. What Data Stays on Your Device

Everything TradeBot0 creates during simulation is stored locally on your device:

- **Windows:** `%APPDATA%\TradeBot0\` (settings, optional Gemini API key encrypted with Windows DPAPI, SQLite market/trade history database, strategy evolution history, rotating log files, and any trade journals you choose to export), plus minimal UI preferences (backdrop mode, balance mask) in WebView storage.
- **Android:** Private app storage (SQLite market/trade history database, strategy evolution history, rotating log files, and temporary exported files cleaned up after sharing/saving), your optional Gemini API key encrypted with Tink AES-256-GCM using Android Keystore, and minimal UI preferences in local WebView storage. Cloud backup (`allowBackup`) and WebView cookies are disabled so local data and keys are not synced to remote backups.

TradeBot0 does not read your contacts, location, photos, microphone, camera, or device advertising IDs. Legacy configuration migration (importing an existing Gemini key from `~/.omniroute/.env` or cleaning old local runtimes) only runs with explicit user action/consent.

## 2. Optional Google Gemini API Key

Entering a Google Gemini API key is optional. Without a key, AI news analysis stays on standby and the five technical strategies continue running locally.

If you choose to enter a key:
- Your key is stored locally only (DPAPI-encrypted on Windows; Android Keystore + Tink AES-256-GCM on Android) and is never sent to the TradeBot0 developer or written into repository files.
- The app sends your key only to Google's Gemini API (`https://generativelanguage.googleapis.com`) in the `x-goog-api-key` HTTPS request header, together with public market news headlines and summaries for classification and regime analysis.
- TradeBot0 does **not** send your local balances, simulated trades, or personal information to Gemini.
- Requests sent to Google Gemini are governed by Google's Gemini API Terms of Service and Privacy Policy.

## 3. Public Network Requests

To display live ETH/USD prices, fetch public market news, and check for optional app updates, TradeBot0 makes direct HTTPS / WebSocket requests from your device to public third-party services:

- **Market quotes & historical OHLCV bars:**
  - Binance (`wss://stream.binance.com:9443/ws/...`, `wss://stream.binance.com:443/ws/...`, `https://api.binance.com/api/v3/ticker/24hr`, and `https://api.binance.com/api/v3/klines` on Android)
  - Kraken (`https://api.kraken.com/0/public/Ticker`, `https://api.kraken.com/0/public/OHLC`)
  - Coinbase (`https://api.exchange.coinbase.com/products/.../ticker`, `/stats`, `/candles`)
  - Yahoo Finance (Windows historical OHLCV via `yfinance`)
- **Public news, macro, and sentiment feeds:**
  - Polymarket (`https://gamma-api.polymarket.com/events`)
  - SEC EDGAR (`https://www.sec.gov/cgi-bin/browse-edgar`)
  - Federal Reserve (`https://www.federalreserve.gov/feeds/press_all.xml`)
  - European Central Bank (`https://www.ecb.europa.eu/rss/press.html`)
  - St. Louis Fed (`https://news.research.stlouisfed.org/feed/`)
  - CoinDesk (`https://www.coindesk.com/arc/outboundfeeds/rss/`)
  - Cointelegraph (`https://cointelegraph.com/rss`)
  - Decrypt (`https://decrypt.co/feed`)
  - The Block (`https://www.theblock.co/rss.xml`)
  - ForexLive (`https://www.forexlive.com/feed/news`)
  - FXStreet (`https://www.fxstreet.com/rss/news`)
  - StockTwits (`https://api.stocktwits.com/api/2/streams/symbol/ETH.X.json`, `BTC.X.json`)
  - Al Jazeera (`https://www.aljazeera.com/xml/rss/all.xml`)
  - Breaking Defense (`https://breakingdefense.com/feed/`)
  - The War Zone (`https://www.twz.com/feed`)
  - gCaptain (`https://gcaptain.com/feed/`)
  - Tom's Hardware (`https://www.tomshardware.com/feeds/all`)
  - TrendForce (`https://www.trendforce.com/news/feed/`)
  - DigiTimes (`https://www.digitimes.com/rss/daily.xml`)
  - TechNews (`https://technews.tw/feed/`)
- **Optional update checks & provider link:**
  - GitHub Releases (`https://github.com/will095614/TradeBot0/releases/latest/download/android-manifest.json` and `.apk` download when checking/updating on Android, or `TRADEBOT0_UPDATE_URL` if manually configured on Windows)
  - Google AI Studio (`https://aistudio.google.com/apikey`), opened in your browser only when you tap **Get a key**

Like any direct internet connection, those third-party servers receive your IP address and standard HTTP headers. TradeBot0 does not operate any proxy, cloud backend, or tracking server of its own.

## 4. Deleting Your Data

You are in full control of your local data:
- **Remove your API key:** Open **Settings** in the app and click **Remove API Key** to delete it from storage and memory immediately.
- **Delete all local data:** Open **Settings** and use **Delete All Local Data** to wipe your API key, simulation history, databases, logs, exports, and saved UI preferences.
- **OS-level removal:** On Windows, choose to delete saved data during uninstall (or delete `%APPDATA%\TradeBot0\`). On Android, use **Settings → Apps → TradeBot0 → Storage → Clear Storage** or uninstall the app.

## 5. Changes & Contact

If TradeBot0's data practices change, this policy will be updated in the repository and in the app. Questions or privacy requests can be submitted at https://github.com/will095614/TradeBot0/issues.
