# TradeBot0

![TradeBot0, a trading arena for ETH: a live chart, five bots, and your own seat in one window. A simulation that never trades real money.](docs/intro/01-arena.webp)

Five trading bots with $100,000 of virtual money each trade ETH/USD on live prices, side by side on your own device. On Windows you can take the sixth seat and trade against them by hand. An AI can read the news for the bots, and they test better settings for themselves over time.

> **This is a simulation.** It does not connect to any real exchange account and never trades real money.

**[Download for Windows](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.1.1.exe)** · **[Download for Android](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V2.1.1.apk)** · [How to install](#download)

The pictures show the real Windows app with sample data. The Android app still has the [earlier design and rules](#android).

## The arena

![How to read the chart: the mountains are the last 24 hours, the sunlight comes from the current price, a bead marks where a bot got in, and dashed lines are its target and stop.](docs/intro/02-picture.webp)

One window shows the chart, what every bot does and why, the ranking, and the news. Press a card to see all settings and trades of its bot. The eye button clears everything away except the price and the candles.

## Five bots, five ideas

![Six cards, one for each seat: Aggressive, Session Mean, ORB Breakout, Conservative, Trailing Guard, and You, each with its equity, its position, and its place in the ranking.](docs/intro/03-seats.webp)

| Bot | What it does | Candles | Leverage | Largest position |
| :--- | :--- | :---: | :---: | :---: |
| **Aggressive Momentum** | Follows a price that breaks out of its range while the market moves in a straight line | 30 min | 3x | 70% |
| **Conservative Reversal** | Trades against an unusually large two-day move once it turns | 1 hour | 1x | 25% |
| **Trailing Guard** | Follows the trend when the fast average crosses the slow one, and its stop moves along | 1 hour | 2x | 40% |
| **ORB Breakout** | Trades the break out of the range from the first hour of US trading | 15 min | 2.5x | 45% |
| **Session Mean** | Trades back to the average of the day when the price is far away from it | 30 min | 1x | 50% |

The bots decide only when one of their candles closes, so they often wait for hours. They skip a trade when the news points the other way or when fees would eat too much of it. Trailing Guard and ORB Breakout also stay out of sideways markets and never trade against the hourly trend. All seats pay the same fee and the same simulated slippage. Whoever loses 15% stops trading until the portfolios are reset.

Every rule and number is in the [README of the Windows app](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows#five-strategies).

## Your seat

![A new order next to the chart: size, leverage, stop loss, and take profit, with entry, stop, and target as lines on the chart, and the buttons Short and Long next to the price.](docs/intro/04-order.webp)

Press **Join** and your card unfolds into the order. You trade by the same rules as the bots, with up to 3x leverage and at most 70% of your equity in one position. The first trade takes you into the ranking, and **Return** leaves without trading. Type a price of your own and the order waits there as a limit order. Your trades never influence the bots.

## The news

![A story with its lean and urgency next to the market direction: leaning up, long only, confidence 72 percent.](docs/intro/05-news.webp)

With a Google Gemini API key (free tier available, subject to Google's terms), the AI reads the headlines of public news sources, sums them up, and judges where each one pushes the price and how urgent it is. When several fresh stories agree, the bots stop trading the other way. That ends after two hours without confirmation, or as soon as the price moves 1% against it. Open a story and the full article appears line by line while Gemini writes it.

The key is optional. It stays on your computer, encrypted by Windows, and is sent only to Google.

## Evolution

![The evolution panel with its interval and recent generations, next to the current settings of Trailing Guard.](docs/intro/06-evolution.webp)

After six hours of trading or 30 closed trades, each bot tries a few small changes on the past 80 days, with the same rules and costs as live trading. It adopts one only if it was clearly better on the older part and again on the newer part, which was not used to pick it. Usually nothing changes. Past simulated results do not guarantee future results.

## Light and language

![The same window in three looks: light in English, automatic at dusk in Traditional Chinese, and dark in Simplified Chinese.](docs/intro/07-looks.webp)

The automatic background knows sunrise and sunset from your Windows time zone, so it never asks for your location. With a Gemini key, headlines and articles follow the language you choose.

## Download

![Three steps: choose a language, install, and take a seat.](docs/intro/08-setup.webp)

### Windows

For Windows 10 and 11 (64-bit).

1. Download [TradeBot0Setup-V4.1.1.exe](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.1.1.exe) and run it.
2. The installer is not commercially code-signed, so Windows SmartScreen may show a prompt. Click **More info**, then **Run anyway**.
3. Choose a language and install. No administrator rights are needed, and an update keeps your portfolios, settings, and history.
4. On the first start, add a Google Gemini API key or go on without one, then choose a background.

### Android

For Android 8.0 and newer (`arm64-v8a`).

1. Download [TradeBot0-Android-V2.1.1.apk](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V2.1.1.apk) and open it.
2. If Android asks, allow your browser or file manager to install unknown apps.
3. On the first start, enter a Google Gemini API key or tap **Skip (Pure Math Standby)**.

<details>
<summary><b>What is different on Android</b></summary>

The Android app has the same five bots, but no seat for you, and it still trades by the earlier rules:

| Bot | Leverage | Largest position | Stop and target |
| :--- | :---: | :---: | :--- |
| Aggressive Momentum | 3x | 70% | Stop 3.5% away, no fixed target, the stop trails the price |
| Conservative Scalper | 1x | 25% | Stop 1.0%, target 1.8% |
| Trailing Profit Guard | 2x | 40% | Stop 1.5%, moved to the entry at +1.0% and then along with the price |
| ORB Breakout | 2.5x | 45% | Stop in the middle of the opening range, target at twice the risk |
| Session Mean Pullback | 1x | 50% | Stop below the average, target at 2.2 times the risk |

- **Filters:** Every signal passes a check for sideways markets, the hourly trend, the direction of the news, and an estimate from past prices of how often the target is reached before the stop.
- **Evolution:** Every six hours or 30 closed trades, the best bots pass their settings on, and the weakest get a mixed and slightly changed set.

</details>

## Source code

| | Branch |
| :--- | :--- |
| Windows app, with all rules, development, and tests | [TradeBot0-For-Windows](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows) |
| Android app | [TradeBot0-For-Android](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Android) |

## Privacy, terms, and your data

- **Your data stays with you.** Settings, trades, and logs are stored on your device. The [Privacy Policy](PRIVACY.md) names everything that is stored and every public source the apps contact.
- **Delete it at any time.** On Windows, remove the API key or all data under **Settings → Data and legal**, when you uninstall, or by deleting `%APPDATA%\TradeBot0\`. On Android, use **Remove API Key** or **Delete All Local Data** in the settings, or **Settings → Apps → TradeBot0 → Storage → Clear Storage**, or uninstall the app.
- **Not financial advice.** See the [Terms of Service & Disclaimer](TERMS.md).
- **Open source.** [MIT License](LICENSE), with the [licenses of third parties](THIRD_PARTY_LICENSES.md) and of the bundled fonts.
- **Developer / Publisher:** `will095614`. **Support & Contact:** https://github.com/will095614/TradeBot0/issues
