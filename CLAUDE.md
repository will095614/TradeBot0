# TradeBot0 for Windows

Desktop simulation arena: five paper-trading strategies and the user, who trades by hand, on
live ETH/USD quotes, with optional Gemini news analysis. Python 3.12 backend, pywebview (Edge WebView2) window,
plain HTML/CSS/JS frontend. The interface speaks English (the default), Traditional and Simplified Chinese; code,
comments and docs are English only.

## Project rules (always apply)

@.agent/rules/coding-standards.md
@.agent/rules/tdd-workflow.md
@.agent/rules/trading-guardrails.md
@.agents/rules/graphify.md

## Commands

Use the project venv, not the system Python.

- Tests: `.venv\Scripts\python.exe -m pytest -q`
- Real-browser UI tests only: `.venv\Scripts\python.exe -m pytest -q tests/test_ui_browser.py`
  (headless Edge via Playwright; set `TB0_UI_SCREENSHOT_DIR` to an existing folder to keep screenshots)
- Run from source: `dev_test.bat gui`
- Build the app and installer: `build_exe.ps1` (`-SkipInstaller` for the app only). It asks you to
  close a TradeBot0 that runs from `dist\`; an installed copy can stay open.

Running from source reads and writes the real `data/` folder. For experiments, set `TRADEBOT0_DATA_DIR` to a
temp folder and `TRADEBOT0_OFFLINE=1` (see `src/paths.py`). The tests do both by themselves (`tests/conftest.py`).

- Which price and news sources still answer: `.venv\Scripts\python.exe scripts\check_sources.py`

## Where things are

- `src/data/live_engine.py`: the arena, one step a second on its own thread; `live_strategy_runner.py`: how the bots trade in it
- `src/data/`: prices (`ws_feed.py`, `quotes.py`), candles (`history.py`, `candles.py`), database (`persistence.py`), the saved
  session (`session_codec.py`), backtest (`timemachine.py`)
- `src/arena/`: exchange, accounts, risk, the user's seat (`manual_seat.py`), ranking, evolution
- `src/competitors/`: `bots.py` (names and sizes of the five), `base.py` (orders and stops), `signals.py` (when they trade)
- `src/intelligence/`: news feeds (`ingestion.py`), the text of a story's page (`material.py`), how stories are read and
  written about (`stories.py`), what they mean for trading
  (`macro_commander.py`), Gemini client, `config_manager.py` (settings and API key)
- `src/gui/dashboard.py`: window plus `_ArenaBridgeApi`, every method JavaScript can call
- `src/gui/view_model.py`: everything the page is told, once per second
- `src/gui/assets/`: `app.js` (the page), `trade.js` (joining the bots, the order, how a trade is staged), `news.js` (the
  news page: articles, the direction, Gemini),
  `app.css`, `chart.js`, `daylight.js` (where the sun stands, for the
  background that follows it: only from the time zone, never a location); shared with the setup window: `words.js`
  (every text in three languages), `glass.js` and `glass.css` (elements, motion, controls), `picture.js` (sky, chart
  and glass, drawn by the graphics card)
- `translations/`: privacy policy and terms in Chinese, shown instead of the English ones
- `src/gui/window_cache.py`: what WebView2 compiled for the graphics card, kept between two starts; `window_size.py`: how
  large the window is on this screen, and how it comes back from full screen
- `installer/window/`: the setup window; `SetupWindow.cs` shows it and runs the hidden installer
- `TradeBot0_Arena.spec` decides what is packaged, `TradeBot0.iss` how it is installed

## Things that are easy to break

- The bots' entry and exit rules live only in `src/competitors/signals.py`. Live trading, the
  `--cli` backtest and evolution all call them, so change a rule there and nowhere else. Rules
  read closed candles only (`tests/test_bots.py`).
- Long and short share one path: `direction` is 1 or -1 everywhere. Never write a rule twice for the two sides.
- Whoever touches seats, exchange or candles holds `engine.lock`; slow work (network, evolution, files) never does.
  `engine.state` is built anew by `publish()` and never changed afterwards. A stopped engine is finished: its database
  takes nothing more, so that it cannot write over the session of the one that took its place.
- The Gemini key is stored only as `dpapi:v1:` ciphertext. Never fall back to plaintext, and
  never let a failed decryption overwrite the stored value (`tests/test_settings.py`).
- News and AI text is untrusted. Build elements only with `h()` from `glass.js`, which sets text as
  text; never use `innerHTML` (`tests/test_ui_contract.py`).
- Every text of the page and of the setup window goes through `tr()` and has a line in `words.js` with both kinds of
  Chinese. English is the key; `#` tells two meanings of one word apart (`Close#position`). Python speaks English only:
  its texts for the user are found again by `heard()`, so a new or changed one needs a line in `PYTHON_WORDS`.
  `tests/test_ui_contract.py` finds missing and left-over lines, and signs of the wrong script.
- Headlines, summaries and articles exist per language (`told` and `articles` of a `Story`). After a change Gemini is
  asked once for the stories on the page; their scores never change. Without a key they stay as the source wrote them.
- The language is chosen first in the setup window, which leaves a note (`setup/language.txt`) that the app takes over
  once, and later only in Settings. The setup window does not ask when the app has a language already.
- Everything that moves on the page has a transition, changing numbers roll (`digits()`), and nothing
  is there only for decoration. Keep it that way.
- Options come from `choice()` and switches from `toggle()` in `glass.js`: both are clicked or dragged,
  and snap to the nearest place. A bead or knob never leaves its track, and no bead or tag on the chart
  covers another. `tests/test_ui_browser.py` moves every one of them to both ends.
- Glass bends what is behind its rim, as real glass does: `bent()` in `picture.js` for panes, and the
  same in `glass.js` for sheets and for a thumb while it is held.
- Closing anything leads back to where it was opened, with its tab, filter and scroll place as they were: by its button, a
  click beside it, Esc, or the back button of a mouse (`goBack()`). `S.way` in `app.js` holds the places the user came
  through. Open something with `open()` or `onward()`, never by setting `S.open`, or it has no way back; only the rail
  (`visit()`) starts afresh. `tests/test_ui_browser.py` takes every way of three steps and asks for the way back.
- No box jumps because a text needs another line: keep the room (`oneOf()`, a minimum height) or let it grow (`grows`).
- A key is tested only when the user presses Test, and the first start goes on only when they press Next. Nothing advances
  by itself. An icon without words has a `tip`: its name and its key, shown next to it. No `title` attributes.
- `S.scene` (see `trade.js`) says what has the window to itself: the chart after the eye button, the clash when the
  user joins the bots, the order next to a larger chart. Every other part goes out over the nearest side of
  the window and comes back from there. A new part of the arena needs its own `away`, or it stays in the way.
- The price stands between Short and Long in the order, and pressing one of them trades. The user wants no plus
  and minus buttons there, and Return in white. The first trade is what takes the user into the ranking; Return
  leaves all as it was. The clash plays once until the app is closed; after that, Join is the way of Return backwards:
  the card grows into the order and the chart glides over, nothing else is thrown out of the window (`grow()`).
- The controls of the chart (length of the candles, scale) stay with it: next to an order they stand at the foot of the
  window. The scale there has a setting of its own (`fit_ticket`).
- An article opens line by line while Gemini writes it (`unroll` in `news.js`), and never appears all at once. It has to be easy
  to read and must say something: what it means for ETH, facts with figures, headings that state the finding. The layout
  Gemini is asked for (`_WRITE` in `stories.py`) is what `piecesOf()` in `news.js` reads; the Android app has the same.
- Pages of stories are untrusted: `material.py` takes only their words, opens only public https addresses, and must stay fast
  on broken pages (the HTML parser of Python takes hours for some).
- The card of the user is blurred, with Join in its middle, until they join for the first time (`locked()` in `trade.js`). From
  then on the tick on it only decides whether they are ranked, and never turns into Join again. Closing without saving takes the joining back (`take_back_joining` in `dashboard.py`).
- A card is one button: pressed anywhere it unfolds into its details and folds back when they close (`become()` in
  `glass.js`). Its rim lights up for a moment only; no card stays lit.
- Most users have a full HD screen (1920x1080). The page gets 1920x1009 of it, or 1536x793 and 1280x649 at 125 and 150% in
  Windows, not the size of the developer's own window: look at these three first, in all three languages. Panels and cards
  go by the room they have themselves (`@container` in `app.css`); the size at which the side panels go behind a button is
  also in `narrow` in `app.js`. `FULL_HD` and `WINDOW_SIZES` in `tests/test_ui_browser.py` are the sizes that are tested.
- The water below the live chart is still: the user wants no waves there. Only the opening, the first start, the
  setup window and the sunrise of the clash have waves.
- Gemini models are listed once, in `config_manager.py` and `MODELS` in `app.js`. The last one is the light
  one, which answers while the chosen one has no free requests left. Check Google's list before changing them.
- The page has to stay light: people run games and AI models next to it. Whatever moves because of new
  prices uses `tween()`, `glide()`, `track()` or `pin` in `glass.js`, never a CSS transition of `left`,
  `width` or colours. No `backdrop-filter` on panes that lie on the picture, and no CSS gradients
  (`shade()` paints them once). `tests/test_ui_browser.py` counts the work.
- Tests and experiments must not open windows in front of the user. Use a headless browser for the page
  and `scripts/run_out_of_sight.py` for anything that opens real windows.
- A release bumps `src/version.py`, `TradeBot0.iss` (two places), and the README installer links
  together (`tests/test_project_files.py`), then the links on the `master` branch and the rolling GitHub release `latest`.
- After changing `TERMS.md`, run `scripts/build_installer_assets.py`: the installer shows a
  formatted copy (`installer/terms.rtf`). The script also draws the logo (`app_icon.ico`, `.png`), every
  size on its own: change `logo()` there, never the files.
- Try installer changes only with a trial build (`TestRoot` in `TradeBot0.iss`, used by
  `tests/test_installer.py`). A normal build removes or updates the TradeBot0 installed on this PC.
- `PRIVACY.md` and `TERMS.md` describe real behaviour. If storage, network endpoints, or
  deletion change, update them in the same change.

## Project skills

These live in `.agent/skills/` and `.agents/skills/`, which Claude Code does not load by
itself. When a task matches, read that folder's `SKILL.md` first and follow it.

| Task | Skill |
| --- | --- |
| Scan US stocks for setups, build a watchlist | `.agent/skills/trader-scanner` |
| Time an entry | `.agent/skills/trader-entry` |
| Set stop and target | `.agent/skills/trader-exit` |
| Simulate the odds of a planned trade | `.agent/skills/trader-timemachine` |
| Size a position | `.agent/skills/trader-budget` |
| Check an order against risk limits | `.agent/skills/trader-risk` |
| Answer codebase questions from the knowledge graph | `.agent/skills/graphify` |
| Design new UI | `.agent/skills/frontend-design` |
| Polish UI that looks generic | `.agents/skills/unslop` |
| Find an animated UI component | `.agent/skills/aimran-library` |
| Build a product mockup or demo | `.agent/skills/stageshow` |
| Hand work over to another agent | `.agent/skills/unified-memory` |

The `trader-*` skills are standalone stock tools, separate from the app. They only write plan
files; they never place orders.
