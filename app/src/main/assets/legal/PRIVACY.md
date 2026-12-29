# TradeBot0 Privacy Policy

**Effective date:** 2026-12-29  
**Developer / Publisher:** will095614  
**Repository & Contact:** https://github.com/will095614/TradeBot0 | https://github.com/will095614/TradeBot0/issues

TradeBot0 is a local simulated trading app for ETH/USD. It runs on your own device with virtual funds only. There are no user accounts, no sign-ins, no analytics SDKs, no ad networks, and no crash-reporting telemetry.

## 1. What Data Stays on Your Device

Everything TradeBot0 creates during simulation is stored locally on your device:

- **Database:** your simulated trades, the evolution history, and the session to continue from, in the private storage of the app.
- **Settings:** the language, the background, the length of the candles and similar choices, in the private storage of the app.
- **Gemini API key (optional):** only in encrypted form (AES-256-GCM). Android keeps the secret for it in its Keystore, where no app can read it.

Trade journals are saved only when you export one, where you choose. Cloud backup and device transfer are switched off, so none of this leaves your phone. The app writes no log files.

TradeBot0 does not read your contacts, location, photos, microphone, camera, or device advertising IDs, and it does not import settings or keys from other apps. The automatic background works out sunrise and sunset on your phone, for the main city of its time zone. It asks for no location and sends nothing.

## 2. Optional Google Gemini API Key

Entering a Google Gemini API key is optional. Without a key, AI news analysis stays on standby and the five technical strategies continue running locally.

If you choose to enter a key:
- Your key is stored locally only (AES-256-GCM, with its secret in the Android Keystore) and is never sent to the TradeBot0 developer or written into repository files.
- The app sends your key only to Google's Gemini API (`https://generativelanguage.googleapis.com`) in the `x-goog-api-key` HTTPS request header, together with public market news (headlines, summaries, the text of an article and public forum posts with the user names of their authors) and the current ETH price, for classification, regime analysis, and writing about them in the language you chose. Before a key is saved, Google is asked whether it works. This happens only when you press **Test**.
- TradeBot0 does **not** send your local balances, simulated trades, or personal information to Gemini.
- Requests sent to Google Gemini are governed by Google's Gemini API Terms of Service and Privacy Policy.

## 3. Public Network Requests

To display live ETH/USD prices and fetch public market news, TradeBot0 makes direct HTTPS / WebSocket requests from your device to public third-party services:

- **Market quotes & historical OHLCV bars:**
  - Binance (`wss://stream.binance.com:9443/ws/...`, `wss://stream.binance.com:443/ws/...`, `https://api.binance.com/api/v3/ticker/24hr`, and `https://api.binance.com/api/v3/klines`)
  - Kraken (`https://api.kraken.com/0/public/Ticker`, `https://api.kraken.com/0/public/OHLC`)
  - Coinbase (`https://api.exchange.coinbase.com/products/.../ticker`, `/stats`, `/candles`)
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
  - DigiTimes (`https://www.digitimes.com/rss/daily.xml`)
  - TechNews (`https://technews.tw/feed/`)
- **The page of a story:** with a Gemini key, the app opens the page of a story at its publisher when you read the story, and, while **Load articles ahead of time** is on, that of the five newest ones as soon as you open the news. It is on at first; you can turn it off under **Settings → Gemini**. It reads only the text, without cookies and without running scripts. The publisher sees your IP address, as with any visit.
- **Links:** the page of a story, Google AI Studio (`https://aistudio.google.com/apikey`) and the issue page of TradeBot0 (`https://github.com/will095614/TradeBot0/issues`), opened in your browser only when you press their buttons.

While the app is in the background it asks for nothing. It does not check for updates.

Like any direct internet connection, those third-party servers receive your IP address and standard HTTP headers. TradeBot0 does not operate any proxy, cloud backend, or tracking server of its own.

## 4. Deleting Your Data

You are in full control of your local data:
- **Remove your API key:** Open **Settings → Gemini** and press **Remove**. It is deleted from storage and memory immediately.
- **Delete all local data:** Under **Settings → Data and legal**, delete all local data to wipe your API key, simulation history, database, and settings. A trade journal you exported to a folder of your own stays there.
- **OS-level removal:** Use **Settings → Apps → TradeBot0 → Storage → Clear Storage** or uninstall the app.

## 5. Changes & Contact

If TradeBot0's data practices change, this policy will be updated in the repository and in the app. Questions or privacy requests can be submitted at https://github.com/will095614/TradeBot0/issues.
