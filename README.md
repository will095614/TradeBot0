# TradeBot0

![TradeBot0 on a computer and on a phone: a live ETH chart, five bots, and your own seat. A simulation that never trades real money.](docs/intro/01-arena.webp)

Five trading bots with $100,000 of virtual money each trade ETH/USD on live prices, side by side on your own computer or phone. You can take the sixth seat and trade against them by hand. An AI can read the news for the bots, and they test better settings for themselves over time.

> **This is a simulation.** It does not connect to any real exchange account and never trades real money.

**[Download for Windows](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.2.0.exe)** · **[Download for Android](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V3.0.0.apk)** · [How to install](#download)

Windows and Android have the same arena with the same rules. The pictures show both real apps with the same sample data.

## The arena

![How to read the chart: the mountains are the last 24 hours, the sunlight comes from the current price, a bead marks where a bot got in, and dashed lines are its target and stop.](docs/intro/02-picture.webp)

One screen shows the chart, what every bot does and why, and the ranking. The news are next to it on a computer and one tap away on a phone. Press a card to see all settings and trades of its bot. The eye button clears everything away except the price and the candles.

## Five bots, five ideas

![Six cards, one for each seat, with its equity, its position, and its place in the ranking. On a phone next to them, the open card of Session Mean with its settings and trades.](docs/intro/03-seats.webp)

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

![A new order on a computer and on a phone: size, leverage, stop loss, and take profit, with entry, stop, and target as lines on the chart, and the buttons Short and Long next to the price.](docs/intro/04-order.webp)

Press **Join** and your card unfolds into the order. You trade by the same rules as the bots, with up to 3x leverage and at most 70% of your equity in one position. The first trade takes you into the ranking, and **Return** leaves without trading. Later the tick on your card only decides whether you are ranked; your position and your money stay as they are. Type a price of your own and the order waits there as a limit order. Your trades never influence the bots.

## The news

![A story on a computer and on a phone, with its lean and urgency, what it means for the price of ETH, and the key points. Next to it the market direction and the stories that weigh most.](docs/intro/05-news.webp)

With a Google Gemini API key (free tier available, subject to Google's terms), the AI reads the headlines of public news sources, sums them up, and judges where each one pushes the price and how urgent it is. When several fresh stories agree, the bots stop trading the other way. That ends after two hours without confirmation, or as soon as the price moves 1% against it. Open a story and the full article appears line by line while Gemini writes it from the text of the original page. It begins with what the story means for the price of ETH, followed by the facts and causes behind it. The five newest articles are loaded ahead when you open the news, which uses more of your Gemini quota; **Settings → Gemini** switches it off.

The key is optional. It stays on your device, encrypted by Windows or Android, and is sent only to Google.

## Evolution

![The evolution panel with its interval and recent generations, and on a phone the current settings of Trailing Guard.](docs/intro/06-evolution.webp)

After six hours of trading or 30 closed trades, each bot tries a few small changes on the past 80 days, with the same rules and costs as live trading. It adopts one only if it was clearly better on the older part and again on the newer part, which was not used to pick it. Usually nothing changes. Past simulated results do not guarantee future results.

## Light and language

![The same window and the same phone in three looks: light in English, automatic at dusk in Traditional Chinese, and dark in Simplified Chinese.](docs/intro/07-looks.webp)

The automatic background knows sunrise and sunset from the time zone of your device, so it never asks for your location. With a Gemini key, headlines and articles follow the language you choose.

## Download

![Three steps on Windows: choose a language, install, and take a seat. On a phone, the app asks for the language on its first start.](docs/intro/08-setup.webp)

### Windows

For Windows 10 and 11 (64-bit).

1. Download [TradeBot0Setup-V4.2.0.exe](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0Setup-V4.2.0.exe) and run it.
2. The installer is not commercially code-signed, so Windows SmartScreen may show a prompt. Click **More info**, then **Run anyway**.
3. Choose a language and install. No administrator rights are needed, and an update keeps your portfolios, settings, and history.
4. On the first start, add and test a Google Gemini API key or go on without one, then choose a background.

### Android

For phones and tablets with Android 10 or newer.

1. Download [TradeBot0-Android-V3.0.0.apk](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V3.0.0.apk) and open it.
2. If Android asks, allow your browser or file manager to install unknown apps.
3. On the first start, choose a language, add a Google Gemini API key or go on without one, and choose a background.

V3.0.0 is a new app that installs over V2. Its rules and accounts are different, so it starts afresh: what V2 had saved, the Gemini key included, is deleted on the first start.

<details>
<summary><b>What is different on Android</b></summary>

- **It trades only while it is on the screen.** In the background the app saves the session and stops. Stops and targets are looked at when it comes back.
- **The parts stand where the screen has room for them:** an upright phone, a phone on its side, folding phones, divided screens, and tablets each have an order of their own.
- **The back button** of the phone does what **Esc** does on Windows: it goes one step back, to where something was opened.
- **Commands** are under **Find** instead of keyboard shortcuts, and an icon without words tells its name when you hold it. On Windows it is enough to point at it.

The [README of the Android app](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Android#readme) has the details.

</details>

## Source code

| | Branch |
| :--- | :--- |
| Windows app, with all rules, development, and tests | [TradeBot0-For-Windows](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows) |
| Android app, with development and tests | [TradeBot0-For-Android](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Android) |

## Privacy, terms, and your data

- **Your data stays with you.** Settings, trades, and logs are stored on your device. The [Privacy Policy](PRIVACY.md) names everything that is stored and every public source the apps contact.
- **Delete it at any time.** Remove the API key under **Settings → Gemini** and all data under **Settings → Data and legal**, or uninstall the app. On Windows, uninstalling asks whether to delete the saved data, too; it is in `%APPDATA%\TradeBot0\`.
- **Not financial advice.** See the [Terms of Service & Disclaimer](TERMS.md).
- **Open source.** [MIT License](LICENSE), with the [licenses of third parties](THIRD_PARTY_LICENSES.md) and of the bundled fonts.
- **Developer / Publisher:** `will095614`. **Support & Contact:** https://github.com/will095614/TradeBot0/issues
