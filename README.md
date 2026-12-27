# TradeBot0 for Windows — ETH/USD Multi-Strategy Simulated Trading System

TradeBot0 for Windows is a simulated trading app that runs on your own Windows computer. Five trading bots with $100,000 of virtual money each trade ETH/USD side by side, and you can take the sixth seat and trade against them by hand. Virtual orders are matched against live market prices, and the bots tune their own settings over time. A built-in AI reads the news and judges market direction, filtering out trade signals that go against the trend. The app speaks English, Traditional Chinese, and Simplified Chinese.

> This is a simulation tool. It does not connect to any real exchange account and never executes real-money trades.

---

## Quick Start

### 1. Using the Installer (Most Users)

1. Download [TradeBot0Setup-V4.1.0.exe](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.1.0.exe) and run the installer.
2. The installer is not commercially code-signed, so Windows SmartScreen may show a prompt. Click "More info" and choose "Run anyway" to continue.
3. Choose a language, then install. TradeBot0 installs for your Windows account only, without administrator rights. If version 3.4.0 or older is installed, Windows asks once for permission to remove it. Your settings and trading history are kept.
4. The first start asks two things: whether you want to add a Google Gemini API key (free tier available, subject to Google's terms; **Go on without a key** runs the bots on prices alone), and which background it should have: light, dark, or one that follows sunrise and sunset.
5. You can change the language at any time in **Settings → Language**.

### 2. Running from Source (Developers)

```powershell
# Once: a Python 3.12 environment with everything the app needs
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Start the app
.\.venv\Scripts\python.exe main.py

# Check that it is complete (prints SELF_TEST_OK)
.\.venv\Scripts\python.exe main.py --self-test

# Backtest of the past month; add --evolve 3 for 95 days with three generations
.\.venv\Scripts\python.exe main.py --cli

# Run all tests
.\.venv\Scripts\python.exe -m pytest -q

# Build the app (dist\TradeBot0_Arena) and its installer (installer-output; needs Inno Setup 6.7+)
powershell -ExecutionPolicy Bypass -File build_exe.ps1
```

`dev_test.bat` offers the same in a small menu. Two environment variables help when trying things out: `TRADEBOT0_DATA_DIR` names another folder for everything the app saves, and `TRADEBOT0_OFFLINE=1` keeps it from using the network.

---

## AI Intelligence

TradeBot0's built-in AI reads market news and judges market direction for you.

### What It Does

- **News summaries**: Collects market news from multiple public sources and condenses it into concise summaries in the language you chose.
- **Market direction**: Analyzes news and market events to judge whether the market favors going long, going short, or staying out. Entry signals that disagree with the AI's direction are blocked outright, and position sizes are adjusted to current conditions.
- **News page**: Every story with its lean and urgency. Open one to read the full article while Gemini writes it, and what the bots did since.

### It Works Without an API Key Too

- **Your key stays on your computer**: The API key you enter is stored locally only. It is never uploaded and never written into the project files.
- **Trading continues while the AI is on standby**: Without an API key, the AI intelligence features go on standby and trading continues as usual, driven by technical indicators and risk rules. Headlines then stay in English, whatever language the app speaks.

---

## Five Strategies

The system runs 5 independent strategy accounts in parallel, each starting with $100,000 in virtual funds:

| Strategy | Leverage | Logic & Risk Parameters |
| :--- | :---: | :--- |
| Aggressive Momentum | 3x | Breakout strategy on 30-minute candles. Enters when a candle closes beyond the range of the last 30 candles while the market moves in a straight line. Up to 70% per trade, stop 2.5 ATR away, no fixed target: the stop follows 4 ATR behind the best price. |
| Conservative Reversal | 1x (spot) | Reversal strategy on 1-hour candles. Waits for an unusually large two-day move and trades against it once a candle closes the other way. Up to 25% per trade, stop 3 ATR, target 6 ATR, out after 48 hours. |
| Trailing Guard | 2x | Trend-following strategy on 1-hour candles. Enters when the 12-hour average crosses the 48-hour average. Up to 40% per trade, first stop 3 ATR away; after each hour the stop follows the 48-hour average at 1.5 ATR and never moves back. |
| ORB Breakout | 2.5x | Opening-range breakout strategy on 15-minute candles. Takes the range of 13:30-14:30 UTC (the start of US trading) and trades a clear close beyond it in the direction of the hourly trend. Up to 45% per trade, stop 2 ATR, target 4 ATR, out after 24 hours. |
| Session Mean | 1x (spot) | Mean-reversion strategy on 30-minute candles. Trades back towards the average price since 00:00 UTC once price has moved more than 4.5 ATR away from it and turns. Up to 50% per trade, stop 2 ATR, target at the average, out after 12 hours. |

ATR is the average size of recent candles. The bots decide only when one of these candles closes, so they often wait for hours. Stops, targets, and time limits are checked every second. The values above are the starting values; evolution can change them within fixed limits.

### The Sixth Seat: You

You start with the same $100,000 and trade by the same rules: 0.05% fee, the same slippage, at most 70% of your equity in one position, leverage up to 3x, and trading stops after a 15% loss.

- **Orders**: Choose size, leverage, stop loss and take profit, then press **Short** or **Long** next to the price. Type a price of your own, or drag it on the chart, and the order waits there as a limit order. **Return** leaves without trading. Below the chart you can change the length of the candles, and whether the scale follows the candles or makes room for your stop and target.
- **Open position**: Move or remove its stop and target, close 25%, 50%, or all of it.
- **Join**: Your card is covered until you press it. The first trade then takes you into the contest with the bots and gives you a place in the ranking. Untick **Compete** to leave again. If you close TradeBot0 without saving, joining is taken back together with your trades.

Your trades never influence the bots or their evolution.

The leaderboard ranks accounts by total equity (equity = cash + margin + unrealized P&L). The fitness score shown next to it combines return, Sharpe ratio, Sortino ratio, and maximum drawdown.

---

## Risk Controls & Parameter Evolution

### 1. Entry Filters

Before a trade signal reaches the matching engine, it passes through these filters in order:

1. **Chop filter** (Trailing Guard and ORB): Reads the efficiency ratio on the 15-minute chart and blocks new entries while the market is choppy (exits are never blocked).
2. **Trend confirmation** (Trailing Guard and ORB): Blocks entries against the moving averages on the 1-hour chart. The other three bots skip both filters: two trade against the last move by design, and Aggressive Momentum has a stricter test of its own.
3. **News direction filter**: The AI may allow only longs, only shorts, or no new trades. The app follows it only when at least two separate fresh stories point the same way and the AI is confident enough. A direction ends after two hours without confirmation, or as soon as the price moves 1% against it. News can enlarge a trade only in its own direction.
4. **Cost check**: Skips a trade when fees and slippage would eat more than a quarter of the amount at risk.

### 2. Parameter Evolution

- **When it runs**: Evolution runs after 6 hours of trading or 30 closed trades, but at most every 30 minutes. You can choose another interval or switch it off.
- **Testing before changing**: Each bot tests a few small changes to its own settings on the past 80 days, with the same rules, filters, and costs as live trading. A change is adopted only if it is clearly better on the older part and again on the newer part, which was not used to pick it. Usually nothing changes. Position size, risk, and leverage never evolve, and bots do not copy each other. Past simulated results do not guarantee future results.

### 3. Matching & Market-Price Protection

- **Slippage simulation**: Matching calculates slippage from market depth and volatility to simulate the impact of a real fill.
- **Connection-loss protection**: If the market price feed drops, the system stops placing new entry orders and shows a connection warning in the interface. It never trades on stale prices.

---

## Project Structure

- `main.py`: Starts the app, a backtest (`--cli`), or the self-test (`--self-test`).
- `src/arena/`: The simulated exchange (`broker_sim.py`), accounts (`portfolio.py`), risk limits (`risk_guard.py`), your seat (`manual_seat.py`), the ranking (`leaderboard.py`), and evolution (`evolution.py`).
- `src/competitors/`: The five bots (`bots.py`, `base.py`), and `signals.py` with the trading rules that live trading, backtests, and evolution share.
- `src/data/`: The live engine (`live_engine.py`) and its trading (`live_strategy_runner.py`), prices (`ws_feed.py`, `quotes.py`), past and running candles (`history.py`, `candles.py`), the database (`persistence.py`, `session_codec.py`), and backtests (`timemachine.py`).
- `src/intelligence/`: News feeds (`ingestion.py`), reading and writing about them (`stories.py`), the market direction (`macro_commander.py`), the Google Gemini client (`gemini_client.py`), and settings (`config_manager.py`).
- `src/gui/`: The window (`dashboard.py`), what the page is told (`view_model.py`), and the page in `assets/`: `app.js` (what is shown), `trade.js` (trading by hand), `chart.js` (the chart), `picture.js` (sky, sea, and glass, drawn by the graphics card), `glass.js` (elements and motion), `words.js` (every text in three languages), and their style sheets.
- `installer/window/`: The setup window that installs, updates, and removes TradeBot0. It shares `picture.js`, `glass.js`, and `words.js` with the app.
- `translations/`: The privacy policy and the terms in Traditional and Simplified Chinese. The English versions count.
- `scripts/`: Tools for development: pictures and texts of the installer, a check of all price and news sources, and a way to run windows out of sight.
- `tests/`: Tests of the trading, the data, the page in a real browser, and the installer.

---

## System Requirements

- **Operating system**: Windows 10 / Windows 11 (64-bit).
- **Python** (running from source): Python 3.12+, see `requirements.txt` for dependencies.
- **Google Gemini, direct connection**: The app connects to the Google Gemini API over HTTPS for news classification and macro decisions. No local AI gateway or Node.js runtime is needed.

---

## Privacy, Terms, Data Deletion & Developer Info

- **Developer / Publisher:** `will095614`
- **Support & Contact:** https://github.com/will095614/TradeBot0/issues
- **License:** [MIT License](LICENSE)
- **Legal & Open-Source Notices:**
  - [Privacy Policy](PRIVACY.md) — documents DPAPI key encryption, local `%APPDATA%\TradeBot0\` storage, optional Gemini API usage, and all outbound market/news endpoints.
  - [Terms of Service & Disclaimer](TERMS.md) — simulation-only notice, no real-money trading, not financial advice.
  - [Third-Party Licenses](THIRD_PARTY_LICENSES.md) — open-source Python runtime package attributions.
- **Deleting Your Data:**
  - Open **Settings → Data and legal** inside the app to remove the API key or delete all local data, or choose to remove saved data during Windows uninstall (`%APPDATA%\TradeBot0\`).

---

## Download

[TradeBot0Setup-V4.1.0.exe](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.1.0.exe) (single download link on GitHub Releases).
