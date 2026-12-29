# TradeBot0 for Android

![TradeBot0 on three phones: the arena with its chart and six seats, a new order below the chart, and a story from the news with what it means for the price of ETH.](docs/01-arena.webp)

Five trading bots with $100,000 of virtual money each trade ETH/USD side by side on live prices, and you can take the sixth seat and trade against them by hand. An AI can read the news for the bots, and they test better settings for themselves over time. The app speaks English, Traditional Chinese, and Simplified Chinese.

> **This is a simulation.** It does not connect to any real exchange account and never trades real money.

New here? The [introduction with pictures](https://github.com/will095614/TradeBot0#readme) shows every part of the app, on Windows and on a phone. This page has the details of the Android app: [install](#install), [how it works on a phone](#on-a-phone), [the bots](#the-bots), [the news](#the-news), and [development](#development).

## Install

For phones and tablets with Android 10 or newer.

1. Download [TradeBot0-Android-V3.0.0.apk](https://github.com/will095614/TradeBot0/releases/download/latest/TradeBot0-Android-V3.0.0.apk) and open it.
2. If Android asks, allow your browser or file manager to install unknown apps.
3. Choose a language and accept the terms, add a Google Gemini API key or go on without one, and choose a background.

**Coming from V2:** V3.0.0 is a new app that installs over the old one. Its rules and accounts are different, so portfolios, trades, settings, and the Gemini key of V2 are not taken over, and what V2 had saved is deleted on the first start.

## On a phone

![The arena on a phone on its side: the navigation, the chart, your card, and the five bots next to each other.](docs/02-sides.webp)

- **Arena:** the chart, the five bots as tiles, and your card. Press a tile to see all settings and trades of its bot. The eye button clears everything away except the price and the candles.
- **Your seat:** press **Join** once and trade by the same rules as the bots, with up to 3x leverage and at most 70% of your equity in one position. The tick on your card decides whether you are ranked among them. Without it your position and your money stay as they are.
- **News and direction:** every story with its lean and its urgency, what they mean together for the bots, and which stories weigh most.
- **Market:** how the market moves, all trades, the standings, and an export of every trade as a CSV file.
- **Find:** every command by name. Those you chose last are kept at the top.
- **Back** always leads to where you came from: a card closes to the page it was opened from, a story to the list or the panel it was found in.
- **Hold an icon** that has no words, and its name appears.
- **Every side and size:** an upright phone, a phone on its side, folding phones, divided screens, and tablets each have an order of their own.
- **In the background** the app saves the session and stops. Nothing trades until it is on the screen again; stops and targets are looked at when it comes back.

## The bots

| Bot | What it does | Candles | Leverage | Largest position |
| :--- | :--- | :---: | :---: | :---: |
| **Aggressive Momentum** | Follows a price that breaks out of its range while the market moves in a straight line | 30 min | 3x | 70% |
| **Conservative Reversal** | Trades against an unusually large two-day move once it turns | 1 hour | 1x | 25% |
| **Trailing Guard** | Follows the trend when the fast average crosses the slow one, and its stop moves along | 1 hour | 2x | 40% |
| **ORB Breakout** | Trades the break out of the range from the first hour of US trading | 15 min | 2.5x | 45% |
| **Session Mean** | Trades back to the average of the day when the price is far away from it | 30 min | 1x | 50% |

The bots decide only when one of their candles closes, so they often wait for hours. All seats pay the same fee and the same simulated slippage, and whoever loses 15% stops trading until the portfolios are reset. Rules, filters, and evolution are those of TradeBot0 for Windows V4.1.1, whose [README](https://github.com/will095614/TradeBot0/tree/TradeBot0-For-Windows#five-strategies) has every number. Past simulated results do not guarantee future results.

## The news

With a Google Gemini API key (free tier available, subject to Google's terms), the AI reads public market news in the language you chose, judges where each story pushes the price and how urgent it is, and decides which way the bots may trade. Open a story and the article appears while Gemini writes it. It begins with what the story means for ETH, followed by the figures and causes behind it.

- The five newest articles are loaded ahead when you open the news. This uses more of your Gemini quota; **Settings → Gemini** switches it off.
- When the free requests of the chosen model run out, a lighter model takes over.
- The key is optional. It stays on your phone, encrypted with the Android Keystore, and is sent only to Google. Without a key the bots trade on prices alone, and headlines stay in English.

## Development

Kotlin and Jetpack Compose, with the sky, the sea, the candles, and the glass drawn by OpenGL ES 3. Android Studio opens this folder as it is. On the command line, with JDK 17 or newer and the Android SDK:

```powershell
# Once: a key for builds to try things out
keytool -genkeypair -keystore debug.keystore -storepass android -keypass android -alias androiddebugkey -keyalg RSA -validity 10000 -dname "CN=Android Debug"

.\gradlew testDebugUnitTest        # all tests, without a phone
.\gradlew assembleDebug            # app\build\outputs\apk\debug
.\gradlew assembleRelease -Pdev    # the shrunk app, signed with the debug key
.\gradlew assembleRelease          # the release, signed with the key that keystore.properties names
```

`-Pdev` adds `.dev` to the name of the package, so that the build is installed next to the app from the release page. `keystore.properties` names `storeFile`, `storePassword`, `keyAlias`, and `keyPassword`; keys never belong in the repository. The version is in `app/build.gradle.kts`.

### Where things are

- `app/src/main/java/com/tradebot0/nativeapp/`
  - `arena/`: the simulated exchange, accounts, risk limits, the seat of the user, the ranking, and evolution
  - `competitors/`: `Signals.kt` (when the bots trade; live trading, backtests, and evolution share it) and `Bots.kt`
  - `data/`: the live engine, prices, candles, the database, the saved session, and `ArenaState.kt` (what the screen is told once a second)
  - `intelligence/`: news feeds, how stories are read, the market direction, the Gemini client, and settings
  - `ui/`: `Stage.kt` (what the user chose and can do), `Place.kt` (where the user is, and where back leads), `Screen.kt` (where everything stands), the pages, `Chart.kt`, and `Picture.kt` with `Shaders.kt` (what the graphics chip draws)
- `app/src/main/assets/`: `words.txt` with every text in three languages, and `legal/` with the privacy policy, the terms, and the licenses
- `app/src/test/`: the tests
- `tools/make_golden.py`: see below

### Same as Windows

`tools/make_golden.py` runs the Windows code on made-up markets and writes down what it does. `ExchangeTest`, `RulesTest`, `MarketTest`, and `NewsTest` ask this app for the same trades, balances to the cent, evolution decisions, and news scores. After a change of the trading rules on Windows, run the script again and port the change.

What is different on a phone:

- The parts stand where the window has room for them (`Fit` and `Places` in `ui/`) and move at once when it changes. `LayoutTest` goes through all sizes from 320 to 1400 dp and fails when parts cover each other.
- **Save and exit** is in the settings. Full screen and keyboard shortcuts are missing; the commands are under **Find**.
- Articles are written from the whole story: from the feed if it sends the text, or else from the page of the story (`Material.kt`), together with what the price has done since.
- A model that is busy or says nothing for 25 seconds is left to the light one at once. On Windows the question waits for up to a minute.
- There is no pointer that hovers, so a new order looks at a long until **Short** is pressed.

### Rules for the screen

- **Back:** whatever opens remembers what it was opened from. `Place` holds the whole way, and `PlaceTest` goes through every place some presses can lead to and asks that closing leads back.
- **Nothing jumps** because a text needs another line. A pane grows smoothly and takes its glass along (`Modifier.pane`, `grows`), `Swap` moves what stands below it, and a text that changes by itself keeps its room: `Say(room = 2)`, or `OneOf` when all its forms are known.
- **Frame rate:** everything moves as fast as the display (`Motion`, `Lively`, `MainActivity.runFast`). Two things are easy to break. vivo phones ignore the rates an app asks for: without a finger on the screen they show an app at 60, unless an `ObjectAnimator` runs on a large view, and `Lively` runs one that paints nothing. On Android 15 and newer, `setFrameRatePowerSavingsBalanced(false)` switches off what the views ask for with `requestedFrameRate`, so it is not used. `dumpsys gfxinfo <package> framestats` tells which `FrameInterval` Android gives the app: 8.3 ms at 120.

## Privacy, terms, and your data

- **Your data stays on your phone.** The [Privacy Policy](PRIVACY.md) names everything that is stored and every public source the app contacts. The app does not check for updates by itself; new versions are on the [release page](https://github.com/will095614/TradeBot0/releases/tag/latest).
- **Delete it at any time:** the key under **Settings → Gemini**, everything under **Settings → Data and legal**, or uninstall the app.
- **Not financial advice.** See the [Terms of Service & Disclaimer](TERMS.md).
- **Open source.** [MIT License](LICENSE), with the [licenses of third parties](THIRD_PARTY_LICENSES.md).
- **Developer / Publisher:** `will095614`. **Support & Contact:** https://github.com/will095614/TradeBot0/issues
