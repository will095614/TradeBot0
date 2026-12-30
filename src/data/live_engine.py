"""The live arena: takes the prices in, lets the bots and the user trade on them once a second, and publishes
what the page shows."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional
import logging
import threading
import time

from src.arena import evolution
from src.arena.broker_sim import BrokerSim
from src.arena.leaderboard import Leaderboard
from src.arena.manual_seat import SEAT_ID, ManualSeat, OrderRefused
from src.arena.order import FillEvent
from src.arena.portfolio import ZERO
from src.competitors.base import START_CASH, BaseCompetitor
from src.competitors.bots import ALL_BOTS
from src.competitors.signals import Candles
from src.data import session_codec
from src.data.candles import SIGNAL_DAYS, CandleBook
from src.data.history import fetch_candles
from src.data.live_strategy_runner import LiveTradingMixin
from src.data.persistence import ArenaStorage
from src.data.quotes import LiveQuote, QuoteCascade
from src.data.ws_feed import StreamingCryptoFeed
from src.gui import view_model
from src.intelligence.gemini_client import GeminiClient
from src.intelligence.macro_commander import MacroCommander
from src.intelligence.material import market_line

logger = logging.getLogger(__name__)

STEP_SEC = 1.0
AUTOSAVE_SEC = 60.0
NEWS_SEC = 300.0
KEPT_FILLS = 200
SHOWN_EVOLUTIONS = 24
# Evolution runs after so many hours of trading, or earlier once enough trades have closed.
EVOLVE_SEC = 6 * 3600
EVOLVE_PAUSE_SEC = 1800
STOP_WAIT_SEC = 3.0


class LiveArenaEngine(LiveTradingMixin):
    """One arena: six seats on one simulated exchange, fed with live prices.

    Threads: "live" does everything that moves the market, "quotes" asks the exchanges while the stream is
    silent, and "history", "news" and "evolution" do slow work beside them. Whoever touches the seats, the
    exchange or the candles holds `lock`. After stop() an engine is finished; a reset takes a new one.
    """

    def __init__(self, initial_cash: Decimal = START_CASH, storage: Optional[ArenaStorage] = None, client: Optional[GeminiClient] = None):
        self.lock = threading.RLock()
        self._stop_event = threading.Event()
        self._threads: Dict[str, threading.Thread] = {}
        self._threads_lock = threading.Lock()

        # Prices
        self.quotes = QuoteCascade()
        self.ws_feed = StreamingCryptoFeed(self._hear)
        self._quote_lock = threading.Lock()
        self._heard: List[LiveQuote] = []  # since the last step
        self.quote: Optional[LiveQuote] = None
        self.market_online = False
        self.book = CandleBook()
        self.base: Optional[Candles] = None  # the closed candles the bots decided on last

        # Seats
        self.bots: List[BaseCompetitor] = [cls(initial_cash) for cls in ALL_BOTS]
        self.you = ManualSeat(initial_cash)
        self.seats = [*self.bots, self.you]
        self.broker = BrokerSim(slippage_pct=Decimal("0.0001"), max_audit_size=500)
        for seat in self.seats:
            self.broker.register_portfolio(seat.portfolio, seat.max_position_ratio)
        self.intents: Dict[str, str] = {bot.portfolio_id: "Loading price history" for bot in self.bots}
        self.rest_until: Dict[str, float] = {}
        self.position_entry_ts: Dict[str, float] = {}
        self._decided_at = 0.0

        # Trades and evolution
        self.fill_records: List[FillEvent] = []
        self._unsaved: List[FillEvent] = []
        self._harvested = 0  # number of the newest trade that was taken over from the exchange
        self.evolution_events: List[Dict[str, Any]] = []
        self.auto_evolve_enabled = True
        self.auto_evolve_interval_sec = EVOLVE_SEC
        self.trades_per_evolution = 30
        self.evolve_clock = 0.0  # seconds of trading since the last evolution
        self.closed_since_evolve = 0

        # News
        self.llm_client = client or GeminiClient()
        self.macro_commander = MacroCommander(self.llm_client)
        self.macro_commander.market = self._market_in_words
        self.load_articles_ahead = True
        self._news_at = 0.0

        self.paused = False
        self.is_bootstrapped = False
        self.live_orders_enabled = False  # trading begins once the page shows the arena
        self._saved_at = time.time()
        self.state: Dict[str, Any] = {}
        self.view = view_model.Publisher()

        self.storage = storage or ArenaStorage()
        self.broker.reset_seq(self.storage.last_fill_seq())
        self._launch_snapshot = self.storage.load_session_snapshot()
        if self._launch_snapshot:
            session_codec.restore(self, self._launch_snapshot)
        self._harvested = self.broker.last_seq
        self.publish()

    # --- Small things -------------------------------------------------------------------------

    def bot(self, pid: str) -> BaseCompetitor:
        return next(b for b in self.bots if b.portfolio_id == pid)

    @property
    def generation(self) -> int:
        return max(b.genome.generation for b in self.bots)

    @property
    def running(self) -> bool:
        return self._runs("live")

    def _runs(self, name: str) -> bool:
        with self._threads_lock:
            thread = self._threads.get(name)
            return thread is not None and thread.is_alive()

    def _begin(self, name: str, work: Callable[[], None]) -> bool:
        """Does work on a thread of its own. False when the engine has stopped or the last one of that name still runs."""

        def run() -> None:
            try:
                work()
            except Exception:
                logger.exception("The thread for %s broke off", name)

        with self._threads_lock:
            thread = self._threads.get(name)
            if self._stop_event.is_set() or thread is not None and thread.is_alive():
                return False
            self._threads[name] = threading.Thread(target=run, daemon=True, name=f"Arena-{name}")
            self._threads[name].start()
            return True

    # --- Start and end --------------------------------------------------------------------------

    def start_live_loop(self) -> None:
        self.ws_feed.start()
        self._begin("live", self._live_loop)
        self._begin("quotes", self._ask_exchanges)

    def stop(self, save: bool = False) -> None:
        """Ends all threads, writes the last trades down, saves the session if asked to, and closes the database for good."""
        self._stop_event.set()
        self.llm_client.stop()
        self.ws_feed.stop()
        with self._threads_lock:
            threads = list(self._threads.values())
        deadline = time.monotonic() + STOP_WAIT_SEC
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(timeout=max(0.1, deadline - time.monotonic()))
        self._save_fills()
        if save:
            self.save_session_state()
        self.quotes.close()
        self.storage.close()

    def start_live_trading(self) -> bool:
        """The page shows the arena now, so trading may begin. False while the prices are still loading."""
        with self.lock:
            if not self.is_bootstrapped:
                return False
            self.live_orders_enabled = True
            self.publish()
            return True

    def toggle_pause(self) -> bool:
        with self.lock:
            self.paused = not self.paused
            with self._quote_lock:
                self._heard.clear()
            self.publish()
            return self.paused

    # --- Prices -------------------------------------------------------------------------------------

    def _hear(self, quote: LiveQuote) -> None:
        """Takes a price from the stream or an exchange. Has a lock of its own, so that the stream never waits for the engine."""
        with self._quote_lock:
            self._heard.append(quote)
            del self._heard[:-1200]

    def _ask_exchanges(self) -> None:
        while not self._stop_event.wait(STEP_SEC):
            if not self.paused and not self.ws_feed.is_fresh():
                quote = self.quotes.fetch(self._stop_event.is_set)
                if quote is not None:
                    self._hear(quote)

    def _live_loop(self) -> None:
        rows = fetch_candles(minutes=1, days=1)
        with self.lock:
            self.book.load_minutes(rows)
            self.is_bootstrapped = True
            self.publish()
        self._begin("history", self._load_history)
        while not self._stop_event.wait(1.002 - time.time() % STEP_SEC):  # just after each full second
            try:
                self._step(time.time())
            except Exception:
                logger.exception("A step of the live loop failed")

    def _load_history(self) -> None:
        """Fetches the 15-minute candles that are missing. Asks again until the newest closed one has arrived."""
        for _ in range(5):
            with self.lock:
                last = self.book.closed[-1]["t"] if self.book.closed else 0.0
            rows = fetch_candles(minutes=15, days=1 if time.time() - last < 80000.0 else SIGNAL_DAYS)
            with self.lock:
                if self.book.load_quarters(rows, time.time()):
                    return
            if self._stop_event.wait(5.0):
                return
        logger.info("The 15-minute candles are incomplete; the bots wait for the next one")

    def _step(self, now: float) -> None:
        """One second of the arena."""
        with self.lock:
            if not self.paused:
                gap = self._take_prices(now)
                if self.market_online and self.live_orders_enabled and self.auto_evolve_enabled:
                    self.evolve_clock += STEP_SEC
                self._harvest_fills()
                self.publish()
                if gap:
                    self._begin("history", self._load_history)
            evolve = not self.paused and self._evolution_is_due()
        self._save_fills()
        if evolve:
            self.evolve_now()
        if now - self._news_at >= self.macro_commander.digest_interval_sec(NEWS_SEC) and not self.paused:
            self.refresh_news()
        if now - self._saved_at >= AUTOSAVE_SEC:
            self.save_session_state()

    def _take_prices(self, now: float) -> bool:
        """Moves the market to the newest price. Returns True when a closed 15-minute candle has to be fetched."""
        with self._quote_lock:
            heard, self._heard = self._heard, []
        quote = heard[-1] if heard else self.quote
        if quote is None or not quote.is_fresh(now):
            if self.market_online:
                self.market_online = False
                logger.warning("No prices any more; trading waits for them")
            return False
        if not self.market_online:
            self.market_online = True
            logger.info("Prices are coming in from %s", quote.source)
        # After a break the price has jumped: a stop on the way is filled where the market is now.
        before = self.quote.price if self.quote is not None and self.quote.is_fresh(now) else quote.price
        self.quote = quote
        prices = [q.price for q in heard] or [quote.price]
        high, low = max(prices), min(prices)
        gap = self.book.tick(now, float(prices[0]), float(high), float(low), float(quote.price))
        self.broker.current_price, self.broker.current_atr = quote.price, Decimal(f"{self.book.swing:.2f}")
        if self.live_orders_enabled:
            self._trade_tick(quote.price, high=max(high, quote.ask), low=min(low, quote.bid), open_price=before, ts=now)
        return gap

    # --- Trades -----------------------------------------------------------------------------------------

    def trade_by_hand(self, action: str, **details: Any) -> Dict[str, Any]:
        """Carries out what the user does in the sixth seat.

        action: "open" (order), "cancel", "levels" (stop, target) or "close" (percent).
        Returns {"ok": True, "waiting": bool} or {"ok": False, "error": text for the user}.
        """
        with self.lock:
            now, you, fill = time.time(), self.you, None
            try:
                if action != "cancel" and (self.paused or not self.market_online or not self.live_orders_enabled):
                    raise OrderRefused("Prices are paused. Resume them to trade" if self.paused else "There is no live price right now")
                if action == "open":
                    fill = you.open(self.broker, details["order"], now)
                elif action == "close":
                    fill = you.close(self.broker, details["percent"], now)
                elif action == "levels":
                    you.move_levels(self.broker, details["stop"], details["target"], now)
                elif action == "cancel":
                    you.cancel(self.broker)
                else:
                    raise OrderRefused(f"Unknown action: {action}")
            except OrderRefused as refused:
                return {"ok": False, "error": str(refused)}
            if fill is not None:
                self._note_fill(fill)
            self._harvest_fills()
            self._saved_at = 0.0  # saved with the next step
            self.publish()
            return {"ok": True, "waiting": you.waiting(self.broker) is not None}

    def _harvest_fills(self) -> None:
        """Takes the new trades over from the exchange. The caller holds the lock."""
        new = [f for f in self.broker.execution_audit if f.fill_seq > self._harvested]
        if new:
            self._harvested = new[-1].fill_seq
            self.closed_since_evolve += sum(f.is_closing_fill and f.portfolio_id != SEAT_ID for f in new)  # evolution learns from the bots only
            self.fill_records = [*self.fill_records, *new][-KEPT_FILLS:]
            self._unsaved += new

    def _save_fills(self) -> None:
        """Writes new trades down, without holding up the market."""
        with self.lock:
            self._harvest_fills()
            fills, self._unsaved = self._unsaved, []
        if fills:
            try:
                self.storage.record_fills(fills, {seat.portfolio_id: seat.title for seat in self.seats})
            except Exception as e:
                logger.warning("%d trades were not written down: %s", len(fills), e)

    def reset_accounts(self) -> None:
        """All six seats start again with their first cash. Settings, trades and generations stay."""
        with self.lock:
            for seat in self.seats:
                seat.portfolio.reset()
                seat.trail_distance = seat.best_price = ZERO
            for orders in (self.broker.active_stops, self.broker.active_targets, self.broker.pending_orders):
                orders.clear()
            self.position_entry_ts.clear()
            self.rest_until.clear()
            self._saved_at = 0.0
            self.publish()

    # --- Evolution ------------------------------------------------------------------------------------------

    def _evolution_is_due(self) -> bool:
        if not self.auto_evolve_enabled:
            return False
        return self.evolve_clock >= self.auto_evolve_interval_sec or self.evolve_clock >= EVOLVE_PAUSE_SEC and self.closed_since_evolve >= self.trades_per_evolution

    def evolve_now(self) -> bool:
        """Reviews the settings of all bots beside the live market. False when that is already going on."""
        return self._begin("evolution", self._evolve)

    def _evolve(self) -> None:
        with self.lock:
            history = Candles.of(self.book.closed)
            genomes = {b.portfolio_id: b.genome for b in self.bots}
        proposals = {pid: evolution.propose(pid, genome, history) for pid, genome in genomes.items()}
        with self.lock:
            if self._stop_event.is_set():
                return
            rankings = Leaderboard.get_rankings({b.portfolio_id: b.portfolio for b in self.bots})
            generation, records = evolution.next_generation(self.bots, rankings, proposals)
            self.evolve_clock, self.closed_since_evolve = 0.0, 0
            improved = ", ".join(r["name"] for r in records if r["changed_genes"])
            self.evolution_events = [*self.evolution_events, {
                "ts": time.time(),
                "to_gen": generation,
                "summary": f"Better settings for {improved}" if improved else "No better settings found, all kept",
            }][-SHOWN_EVOLUTIONS:]
            self._saved_at = 0.0
            self.publish()
        for record in records:
            logger.info("Generation %d: %s %s", generation, record["name"], record["note"])
        self.storage.save_generation(generation, records)

    def toggle_auto_evolve(self) -> bool:
        with self.lock:
            self.auto_evolve_enabled = not self.auto_evolve_enabled
            self.publish()
            return self.auto_evolve_enabled

    def set_auto_evolve_interval(self, seconds: int) -> None:
        with self.lock:
            self.auto_evolve_interval_sec = max(60, int(seconds))
            self.publish()

    # --- News ---------------------------------------------------------------------------------------------------

    @property
    def reading_news(self) -> bool:
        return self._runs("news")

    def _market_in_words(self, since: float) -> str:
        """How prices stand, and what they did since this moment. For Gemini."""
        with self.lock:
            q = self.quote
            if q is None:
                return ""
            return market_line(self.book.charts().values(), float(q.price), float(q.change_24h_pct), float(q.low_24h), float(q.high_24h), since, time.time())

    def refresh_news(self) -> bool:
        """Fetches and reads the news beside the live market. False when that is already going on."""
        self._news_at = time.time()

        def work() -> None:
            self.macro_commander.run_digest_sync(self._stop_event)
            self.publish()

        return self._begin("news", work)

    def speak(self, language: str) -> None:
        """Tells the news in another language from now on, and has those on the page read again in it."""

        def work() -> None:
            self.macro_commander.retell(self._stop_event.is_set)
            self.publish()

        if self.macro_commander.speak(language):
            self._begin("words", work)
        self.publish()

    def update_gemini_api_key(self, api_key: Optional[str]) -> None:
        """Uses another key from now on. An empty one switches Gemini off."""
        self.llm_client.use(api_key=api_key)
        if self.running and api_key:
            self.refresh_news()

    # --- The session ----------------------------------------------------------------------------------------------

    def save_session_state(self) -> bool:
        """Saves what is needed to go on from here."""
        self._saved_at = time.time()
        with self.lock:
            self._harvest_fills()
            snapshot = session_codec.snapshot_of(self)
        try:
            self.storage.save_session_snapshot(snapshot)
        except Exception as e:
            logger.error("The session was not saved: %s", e)
            return False
        return True

    def discard_session_progress(self) -> None:
        """Puts back the session this start began with ("Close without saving"). To be called after stop(): the
        session was saved every minute, so not saving at the end would still keep nearly everything."""
        storage = ArenaStorage(self.storage.db_path)
        if self._launch_snapshot:
            storage.save_session_snapshot(self._launch_snapshot)
        else:
            storage.clear_session_snapshot()
        storage.close()

    # --- What the page is told ----------------------------------------------------------------------------------------

    def publish(self) -> None:
        """Builds the state for the page. It is never changed afterwards, so it can be read without the lock."""
        with self.lock:
            self.state = view_model.build(self)
