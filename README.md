# TradeBot0 — ETH/USD Multi-Strategy Simulated Trading System

TradeBot0 is a locally run ETH/USD multi-strategy simulated trading app. It runs 5 quantitative strategies in parallel, each with $100,000 in virtual funds ($500,000 total), matching virtual orders against live market quotes and automatically tuning strategy parameters over time. Its built-in AI reads the news and judges market direction, filtering out trading signals that go against the trend.

> This app is a simulation tool. It does not connect to any real exchange account and never executes real-money trades.

![01 — TradeBot0 Quant Arena simulated trading cover slide (no real money)](docs/intro/slide-01.jpg)

---

![02 — What Is TradeBot0: simulated ETH/USD five-strategy trading arena using virtual funds](docs/intro/slide-02.jpg)

TradeBot0 is a simulated trading app for ETH/USD. Five quantitative strategies compete side by side in one arena, each trading with $100,000 in virtual funds ($500,000 total) against live market prices. Orders are matched virtually, so every trade feels real — except no real money is ever at stake.

No real money, no fear of losses. It is made for anyone who wants to learn trading or try out strategies without risking a cent.

---

![03 — Three trading study pain points addressed by systematic rules and simulation](docs/intro/slide-03.jpg)

Most people run into the same three problems when they start trading:

1. **Trading on gut feeling** — decisions made on impulse, without a system, easily turn into losses.
2. **No idea which strategy is best** — there are countless strategies out there, and no easy way to compare them fairly.
3. **Watching charts alone is exhausting** — staring at the screen all day, afraid to miss a move.

TradeBot0 is built to answer all three. Every trade follows a written, testable rule instead of a hunch. Five different strategies run side by side on the same market and the same capital, so you can see clearly which one actually performs. And the whole thing runs on its own, around the clock — you don't have to watch it.

---

![04 — How TradeBot0 works: five strategies, AI news analysis, and automated parameter evolution](docs/intro/slide-04.jpg)

Everything runs on virtual funds — no real money, so wins and losses are just practice. Three things make it work:

- **Five strategies compete head-to-head.** Aggressive, conservative, trailing, breakout, and mean reversion run together on the same market, so the best approach proves itself in the open.
- **Automated parameter evolution.** Strong strategies pass on their parameters to the next generation while weak ones are replaced, adapting parameters over time (past simulated scores do not guarantee future results).
- **AI intelligence reads the direction.** The built-in AI reads market news every day, judges the big direction, and only lets the strategies trade with the trend.

---

![05 — Five quantitative strategies competing side by side with virtual capital](docs/intro/slide-05.jpg)

The system runs 5 independent strategy accounts in parallel, each starting with $100,000 in virtual funds:

| Strategy | Leverage | Logic & Risk Parameters |
| :--- | :---: | :--- |
| Aggressive Momentum | 3x | Trend-following momentum strategy. Allocates 70% per trade, 3.5% fixed stop-loss, no fixed take-profit, dynamic trailing stop. |
| Conservative Scalper | 1x (spot) | RSI mean-reversion scalping strategy. Allocates 25% per trade, 1.0% fixed stop-loss, 1.8% fixed take-profit. |
| Trailing Profit Guard | 2x | Trend-following strategy. Allocates 40% per trade, 1.5% fixed stop-loss; once profit reaches +1.0%, break-even protection kicks in, then the stop moves up in steps with price extremes. |
| ORB Breakout | 2.5x | 15-minute opening-range breakout strategy. Stop-loss at the range midpoint, target 2.0R, range resets daily at 00:00 UTC. |
| Session Mean Pullback | 1x (spot) | Range typical-price mean-reversion strategy, using the typical price as its reference, target 2.2R. |

The leaderboard ranks accounts by total equity (equity = cash + margin + unrealized P&L). Sharpe ratio, Sortino ratio, and maximum drawdown are used to score strategies when evolution tunes their parameters.

---

![06 — Four sequential entry filters: chop filter, trend confirmation, macro direction, and historical bootstrap check](docs/intro/slide-06.jpg)

Before a trade signal reaches the matching engine, it passes through four filters in order. A signal has to clear all of them before any order is placed:

1. **Chop filter**: Reads the efficiency ratio on the 15-minute chart and blocks new entries while the market is choppy (exits are never blocked).
2. **Trend confirmation**: Compares the moving-average alignment on the 1-hour chart to make sure short-term signals follow the medium-to-long-term trend.
3. **Macro direction filter**: The AI assesses macro information and vetoes any strategy signal that conflicts with its direction.
4. **Historical bootstrap check**: Resamples recent 5-minute returns to estimate historical target-vs-stop frequencies before entering (historical estimates do not guarantee future market outcomes).

---

![07 — Virtual capital allocation limits per strategy account](docs/intro/slide-07.jpg)

Each strategy gets its own account and its own slice of the virtual funds, with a cap on how much of its account it can put into a single trade:

- Aggressive Momentum: up to 70% per trade (higher risk profile).
- Conservative Scalper: up to 25% per trade (smaller position sizing).
- Trailing Profit Guard: up to 40% per trade.
- ORB Breakout: up to 45% per trade.
- Session Mean Pullback: up to 50% per trade.

Because the money is split across five independent accounts, one loss never wipes out everything. A bad day for one strategy leaves the other four untouched.

---

![08 — AI Intelligence Hub summarizing public market news and macro stance](docs/intro/slide-08.jpg)

TradeBot0's built-in AI reads market news and judges market direction for you:

- **News summaries**: Collects market news from multiple public sources and condenses it into concise English summaries.
- **Market direction**: Analyzes news and market events to judge whether the market favors going long, going short, or staying out. Entry signals that disagree with the AI's direction are blocked outright, and position sizes are adjusted to current conditions.
- **Intelligence Hub**: A live intelligence stream. Open any item to read the AI's in-depth analysis. Intelligence updates automatically every day — open the app and it's there, no need to hunt for news yourself.

**It works without an API key too.** The API key you enter is stored locally only — never uploaded, never written into the project files. Without an API key, the AI intelligence features go on standby and trading continues as usual, driven by technical indicators and risk rules.

---

![09 — Self-Evolution parameter tuning every 6 hours](docs/intro/slide-09.jpg)

The strategies don't stay fixed — they evolve while the app runs:

- **Keep the good**: Strategies that perform well keep their parameters for the next generation.
- **Drop the bad**: Poor performers have their parameters crossed over and mutated, so their losing settings disappear for good.
- **Every 6 hours**: Evolution runs after every 6 hours of operation or 30 closed trades (with a 30-minute cooldown). Aggressive Momentum and Trailing Profit Guard keep their no-fixed-take-profit design.

Over time, the arena retains top-scoring configurations from recent sessions and mutates lower-scoring ones to adapt parameters to recent market conditions (without guaranteeing future profitability).

---

![10 — Three steps to start: download, optional Gemini API key, and launch](docs/intro/slide-10.jpg)

Download, fill in, start — three steps and you're running:

1. **Download & Install** — Get the installer from GitHub and run it.
2. **Optional: Enter Your API Key** — Enter your Google Gemini API key in the setup wizard (free tier available, subject to Google's terms), or continue without a key in Pure Math standby mode.
3. **Press Start** — Click test and launch, and the five strategies start trading.

---

![11 — Closing slide: simulated trading with virtual funds only](docs/intro/slide-11.jpg)

Five strategies, AI intelligence, and self-evolution — all waiting for you in TradeBot0. Download the installer and start now.

---

## Versions

### Windows Desktop

Available now, for Windows 10 / Windows 11 (64-bit). Download the installer, install it, and start; a Google Gemini API key is optional.

**New in V4.1.0:** The app and its setup speak English, Traditional Chinese, and Simplified Chinese; you choose when the setup starts. Since V4.0.0 you can also take a sixth seat and trade by hand against the five strategies, the app and its setup are redesigned, and the strategies trade and evolve by new rules. The slides and tables above describe the earlier rules, which the Android app still uses; the current ones are in the [README of the Windows branch](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows#five-strategies).

Source code and development: [TradeBot0-For-Windows](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows) .

### Android

Available now, for Android 8.0+ (`arm64-v8a`). Download the APK, install it, and enter your Google Gemini API key (optional) to start.

Source code and development: [TradeBot0-For-Android](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Android) .

---

## Download

### Windows

1. Download [TradeBot0Setup-V4.1.0.exe](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.1.0.exe) and run the installer. It asks for your language first.
2. The installer is not commercially code-signed, so Windows SmartScreen may show a prompt. Click "More info" and choose "Run anyway" to continue.
3. On first launch, add your Google Gemini API key or go on without one, choose a background, and you are ready to go.

### Android

1. Download [TradeBot0-Android-V2.1.1.apk](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V2.1.1.apk) on your Android device (Android 8.0+, `arm64-v8a`).
2. Open the APK to install. If Android prompts for permission, enable "Install unknown apps" for your browser or file manager.
3. On first launch, optionally enter your Google Gemini API key (or tap **Skip (Pure Math Standby)**), and you are ready to go.

---


## Privacy, Terms, Data Deletion & Developer Info

- **Developer / Publisher:** `will095614`
- **Support & Contact:** https://github.com/will095614/TradeBot0/issues
- **License:** [MIT License](LICENSE)
- **Legal & Open-Source Notices:**
  - [Privacy Policy](PRIVACY.md) — details local storage (DPAPI on Windows, Android Keystore + Tink AES-256-GCM on Android), optional Google Gemini API usage, and every public market/news/forum endpoint contacted.
  - [Terms of Service & Disclaimer](TERMS.md) — simulation-only notice, no real-money trading, not financial advice.
  - [Third-Party Licenses](THIRD_PARTY_LICENSES.md) — open-source library licenses and SIL OFL 1.1 notices for bundled Android fonts (`Inter`, `JetBrains Mono`).
- **Deleting Your Data:**
  - **In-app (Windows & Android):** Open **Settings** to use **Remove API Key** or **Delete All Local Data**.
  - **OS-level:** On Windows, choose to remove saved data during uninstall (or delete `%APPDATA%\TradeBot0\`). On Android, use **Settings → Apps → TradeBot0 → Storage → Clear Storage** or uninstall.
