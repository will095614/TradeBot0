package com.tradebot0.nativeapp.data

import com.tradebot0.nativeapp.arena.BrokerSim
import com.tradebot0.nativeapp.arena.COIN
import com.tradebot0.nativeapp.arena.Evolution
import com.tradebot0.nativeapp.arena.FillEvent
import com.tradebot0.nativeapp.arena.HandOrder
import com.tradebot0.nativeapp.arena.ManualSeat
import com.tradebot0.nativeapp.arena.OrderRefused
import com.tradebot0.nativeapp.arena.OrderSide
import com.tradebot0.nativeapp.arena.ZERO
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.competitors.BASE_SEC
import com.tradebot0.nativeapp.competitors.Bot
import com.tradebot0.nativeapp.competitors.CHOP_LEVEL
import com.tradebot0.nativeapp.competitors.CHOP_WINDOW
import com.tradebot0.nativeapp.competitors.Candles
import com.tradebot0.nativeapp.competitors.MAX_COST_R
import com.tradebot0.nativeapp.competitors.RULES
import com.tradebot0.nativeapp.competitors.START_CASH
import com.tradebot0.nativeapp.competitors.Seat
import com.tradebot0.nativeapp.competitors.Setup
import com.tradebot0.nativeapp.competitors.TrendFilters
import com.tradebot0.nativeapp.competitors.atr
import com.tradebot0.nativeapp.competitors.costInR
import com.tradebot0.nativeapp.competitors.latestSetup
import com.tradebot0.nativeapp.competitors.openingRange
import com.tradebot0.nativeapp.competitors.sessionMean
import com.tradebot0.nativeapp.competitors.trendStop
import com.tradebot0.nativeapp.intelligence.GeminiClient
import com.tradebot0.nativeapp.intelligence.MacroCommander
import com.tradebot0.nativeapp.intelligence.marketLine
import com.tradebot0.nativeapp.intelligence.NewsCollector
import java.math.BigDecimal
import java.math.RoundingMode
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.thread
import kotlin.concurrent.withLock
import kotlin.math.max

private const val STEP_SEC = 1.0
private const val AUTOSAVE_SEC = 60.0
private const val NEWS_SEC = 300.0
internal const val SHOWN_EVOLUTIONS = 24

/** Evolution runs after so many hours of trading, or earlier once enough trades have closed. */
private const val EVOLVE_SEC = 6 * 3600
private const val EVOLVE_PAUSE_SEC = 1800
internal const val TRADES_PER_EVOLUTION = 30

/** A setup is only taken this long after its candle closed; later the price has moved on. */
private const val SETUP_FRESH_SEC = 120.0
private const val MIN_REST_SEC = 60

/** Candles handed to the rules. The longest one looks back about ten days. */
private const val RULE_CANDLES = 2000

/** What the user asks of the sixth seat. */
sealed interface HandAction {
    data class Open(val order: HandOrder) : HandAction
    data object Cancel : HandAction
    data class Levels(val stop: Double?, val target: Double?) : HandAction
    data class Close(val percent: Int) : HandAction
}

/**
 * One arena: six seats on one simulated exchange, fed with live prices.
 *
 * Threads: "live" does everything that moves the market, once a second, "quotes" asks the exchanges while the stream is
 * silent, and "history", "news" and "evolution" do slow work beside them. Whoever touches the seats, the exchange or the
 * candles holds the lock. After stop() an engine is finished; a reset takes a new one. While the app is in the background it
 * sleeps: nothing trades, as if the prices were gone.
 */
class LiveEngine(private val storage: Storage, private val http: Http?, private val client: GeminiClient, collector: NewsCollector, private val onState: (ArenaState) -> Unit) {
    private val lock = ReentrantLock()
    private val stopped = CountDownLatch(1)
    private val threads = HashMap<String, Thread>()
    private val isStopped get() = stopped.count == 0L

    // Prices
    private val quotes = http?.let { QuoteCascade(it) }
    private val stream = PriceStream((http as? OkHttp)?.client, ::hear)
    private val heard = ArrayList<LiveQuote>() // since the last step; has a lock of its own, so that the stream never waits
    var quote: LiveQuote? = null
        private set
    var marketOnline = false
        private set
    val book = CandleBook()
    private var base: Candles? = null // the closed candles the bots decided on last

    // Seats
    val bots: List<Bot> = Bot.all()
    val you = ManualSeat(START_CASH)
    val seats: List<Seat> = bots + you
    val broker = BrokerSim(BigDecimal("0.0001"), keptFills = 500)
    val intents = bots.associateTo(HashMap()) { it.portfolioId to "Loading price history" }
    private val restUntil = HashMap<String, Double>()
    val positionEntryTs = HashMap<String, Double>()
    private var decidedAt = 0.0

    // Trades and evolution
    var fillRecords = emptyList<FillEvent>()
    private var unsaved = emptyList<FillEvent>()
    private var harvested = 0L // number of the newest trade that was taken over from the exchange
    var evolutions = emptyList<EvolutionEvent>()
    var autoEvolve = true
    var evolveEverySec = EVOLVE_SEC
    var evolveClock = 0.0 // seconds of trading since the last evolution
    var closedSinceEvolve = 0

    // News
    val news = MacroCommander(client, collector).apply { market = { since -> lock.withLock { quote?.let { q -> marketLine(book.charts(), q.price.toDouble(), q.change24hPct.toDouble(), q.low24h.toDouble(), q.high24h.toDouble(), since, now()) } ?: "" } } }
    private var newsAt = 0.0

    var paused = false
        private set
    @Volatile private var asleep = false
    var isBootstrapped = false
        private set
    var liveOrders = false // trading begins once the screen shows the arena
        private set
    private var savedAt = now()
    private val launchSnapshot: Map<*, *>?

    init {
        broker.let { b -> seats.forEach { b.register(it.portfolio, it.maxPositionRatio) } }
        broker.resetSeq(storage.lastFillSeq())
        launchSnapshot = storage.loadSession()
        launchSnapshot?.let { restore(this, it) }
        harvested = broker.lastSeq
    }

    // --- Small things -------------------------------------------------------------------------

    private fun bot(pid: String) = bots.first { it.portfolioId == pid }
    val generation: Int get() = bots.maxOf { it.genome.generation }
    val readingNews: Boolean get() = runs("news")
    val evolving: Boolean get() = runs("evolution")

    private fun runs(name: String) = synchronized(threads) { threads[name]?.isAlive == true }

    /** Does work on a thread of its own. False when the engine has stopped or the last one of that name still runs. */
    private fun begin(name: String, work: () -> Unit): Boolean = synchronized(threads) {
        if (isStopped || threads[name]?.isAlive == true) return false
        threads[name] = thread(name = "Arena-$name", isDaemon = true) {
            try { work() } catch (_: InterruptedException) { } catch (e: Exception) { report("The thread for $name broke off", e) }
        }
        true
    }

    private fun report(what: String, e: Exception) = System.err.println("TradeBot0: $what: $e")

    /** Waits, and says whether the engine goes on. */
    private fun wait(seconds: Double) = !stopped.await((seconds * 1000).toLong(), TimeUnit.MILLISECONDS)

    /** Tells the screen how things are. */
    fun publish() = lock.withLock { onState(stateOf(this)) }

    // --- Start and end --------------------------------------------------------------------------

    fun start() {
        stream.start()
        begin("live", ::liveLoop)
        begin("quotes", ::askExchanges)
    }

    /** The app went to the background: the session is saved and nothing trades. */
    fun sleep() {
        if (asleep || isStopped) return
        asleep = true
        stream.stop()
        begin("save") { saveFills(); saveSession() }
    }

    /** The app is back. What the chart has missed is fetched. */
    fun wake() {
        if (!asleep || isStopped) return
        asleep = false
        stream.start()
        begin("minutes") {
            val rows = http?.let { fetchCandles(it, minutes = 1, days = 1) }.orEmpty()
            lock.withLock { book.loadMinutes(rows) }
            publish()
            begin("history", ::loadHistory)
        }
    }

    /** Ends all threads, writes the last trades down, saves the session if asked to, and closes the database for good. */
    fun stop(save: Boolean) {
        stopped.countDown()
        client.stop()
        stream.stop()
        val running = synchronized(threads) { threads.values.toList() }
        val deadline = System.nanoTime() + 3_000_000_000L
        for (t in running) if (t !== Thread.currentThread()) t.join(max(100L, (deadline - System.nanoTime()) / 1_000_000))
        saveFills()
        if (save) saveSession()
        storage.close()
    }

    /** The screen shows the arena now, so trading may begin. Nothing happens while the prices are still loading. */
    fun startTrading() = lock.withLock {
        if (isBootstrapped) liveOrders = true
        publish()
    }

    fun togglePause() = lock.withLock {
        paused = !paused
        synchronized(heard) { heard.clear() }
        publish()
    }

    // --- Prices -------------------------------------------------------------------------------------

    private fun hear(quote: LiveQuote) = synchronized(heard) {
        heard.add(quote)
        if (heard.size > 1200) heard.removeAt(0)
    }

    private fun askExchanges() {
        while (wait(STEP_SEC)) if (!paused && !asleep && !stream.isFresh()) quotes?.fetch { isStopped || asleep }?.let(::hear)
    }

    private fun liveLoop() {
        val rows = http?.let { fetchCandles(it, minutes = 1, days = 1) }.orEmpty()
        lock.withLock {
            book.loadMinutes(rows)
            isBootstrapped = true
            publish()
        }
        begin("history", ::loadHistory)
        while (wait(1.002 - now().mod(STEP_SEC))) { // just after each full second
            try { if (!asleep) step(now()) } catch (e: InterruptedException) { throw e } catch (e: Exception) { report("A step of the live loop failed", e) }
        }
    }

    /** Fetches the 15-minute candles that are missing. Asks again until the newest closed one has arrived. */
    private fun loadHistory() {
        repeat(5) {
            val last = lock.withLock { book.closed.lastOrNull()?.t ?: 0.0 }
            val rows = http?.let { fetchCandles(it, minutes = 15, days = if (now() - last < 80000.0) 1 else SIGNAL_DAYS) }.orEmpty()
            if (lock.withLock { book.loadQuarters(rows, now()) }) return
            if (!wait(5.0)) return
        }
    }

    /** One second of the arena. */
    internal fun step(now: Double) {
        val evolve = lock.withLock {
            if (!paused) {
                val gap = takePrices(now)
                if (marketOnline && liveOrders && autoEvolve) evolveClock += STEP_SEC
                harvest()
                publish()
                if (gap) begin("history", ::loadHistory)
            }
            !paused && evolutionIsDue()
        }
        saveFills()
        if (evolve) evolveNow()
        if (!paused && now - newsAt >= news.refreshEvery(NEWS_SEC)) refreshNews()
        if (now - savedAt >= AUTOSAVE_SEC) saveSession()
    }

    /** Moves the market to the newest price. Returns true when a closed 15-minute candle has to be fetched. */
    private fun takePrices(now: Double): Boolean {
        val new = synchronized(heard) { heard.toList().also { heard.clear() } }
        val q = new.lastOrNull() ?: quote
        if (q == null || !q.isFresh(now)) {
            marketOnline = false
            return false
        }
        marketOnline = true
        // After a break the price has jumped: a stop on the way is filled where the market is now.
        val before = quote?.takeIf { it.isFresh(now) }?.price ?: q.price
        quote = q
        val prices = new.map { it.price }.ifEmpty { listOf(q.price) }
        val high = prices.max()
        val low = prices.min()
        val gap = book.tick(now, prices[0].toDouble(), high.toDouble(), low.toDouble(), q.price.toDouble())
        broker.currentPrice = q.price
        broker.currentAtr = exact(book.swing)
        if (liveOrders) tradeTick(q.price, maxOf(high, q.ask), minOf(low, q.bid), before, now)
        return gap
    }

    private fun exact(v: Double) = BigDecimal(v).setScale(2, RoundingMode.HALF_EVEN)

    // --- Trading: entries on closed candles, exits on every tick -----------------------------------------------

    /** Stops and targets first, then time limits and trailing stops, then new entries. */
    internal fun tradeTick(price: BigDecimal, high: BigDecimal, low: BigDecimal, open: BigDecimal, ts: Double) {
        broker.onTick(price, ts, high, low, open).forEach(::noteFill)
        for (bot in bots) {
            if (bot.portfolio.direction == 0) continue
            bot.followPrice(broker, price, ts)
            val limit = RULES.getValue(bot.portfolioId).holdSec
            if (limit != null && ts - positionEntryTs.getOrPut(bot.portfolioId) { ts } >= limit) bot.exitTicket(ts)?.let(broker::submit)?.let(::noteFill)
        }
        news.checkPrice(price.toDouble())
        onClosedCandle(price, ts)
    }

    private fun money(v: BigDecimal) = "%,.2f".format(Locale.US, v)

    /** Remembers since when a position is open. After a close a bot rests before it may trade again. */
    private fun noteFill(fill: FillEvent) {
        val pid = fill.portfolioId
        if (!fill.isClosing) {
            positionEntryTs.getOrPut(pid) { fill.timestamp }
            return
        }
        if (broker.portfolios.getValue(pid).direction == 0) positionEntryTs.remove(pid)
        val rule = RULES[pid] ?: return // the user needs no rest between trades
        restUntil[pid] = fill.timestamp + max(MIN_REST_SEC, rule.restSec)
        intents[pid] = waitingText(pid)
        val gain = (if (fill.realizedPnl.signum() >= 0) "+$" else "-$") + money(fill.realizedPnl.abs())
        news.record(pid, "Closed ${fill.positionSide.name.lowercase()} ${plain(fill.qty)} $COIN at ${money(fill.price)}, $gain")
    }

    private fun plain(qty: BigDecimal) = qty.stripTrailingZeros().toPlainString()
    private fun way(side: Int) = if (side > 0) "long" else "short"

    /** Runs once for each closed 15-minute candle: the stop of the trend bot, and new entries. */
    private fun onClosedCandle(price: BigDecimal, ts: Double) {
        val ended = (book.closed.lastOrNull()?.t ?: return) + BASE_SEC
        if (ended == decidedAt || ended > ts) return
        decidedAt = ended
        val base = Candles.of(book.closed.takeLast(RULE_CANDLES)).also { this.base = it }
        for (bot in bots) {
            val pid = bot.portfolioId
            if (bot.portfolio.direction != 0) {
                refreshStop(bot, base, ts)
                continue
            }
            val awake = ts - ended <= SETUP_FRESH_SEC && ts >= (restUntil[pid] ?: 0.0)
            val setup = if (awake) latestSetup(pid, base, bot.ruleGenes) else null
            if (setup == null) intents[pid] = waitingText(pid) else openPosition(bot, setup, price, ts)
        }
    }

    /** Moves the trend bot's stop after each hour. Gives a momentum position from a saved session its distance back. */
    private fun refreshStop(bot: Bot, base: Candles, ts: Double) {
        val pid = bot.portfolioId
        if (pid != "comp_trail" && pid != "comp_agg") return
        val b = base.every(RULES.getValue(pid).sec)
        if (b.size < 60) return
        if (pid == "comp_trail") bot.tightenStop(broker, exact(trendStop(b, bot.ruleGenes, bot.portfolio.direction).last()), ts)
        else if (bot.trailDistance.signum() <= 0) bot.trailDistance = exact(bot.ruleGenes.getValue("exit_atr") * atr(b).last())
    }

    /** Why the market is not one for the two trend bots, or null when it is. */
    private fun trendObjection(side: Int): String? {
        val base = base
        if (base == null || base.size <= CHOP_WINDOW || TrendFilters(base, base.every(3600)).allow(side, base.size - 1)) return null
        val straight = book.straightness
        return if (straight != null && straight < CHOP_LEVEL) "prices move sideways" else "the hourly trend points the other way"
    }

    /** Sends a setup through the filters and to the exchange. Returns true when a position opened. */
    internal fun openPosition(bot: Bot, setup: Setup, price: BigDecimal, ts: Double): Boolean {
        val pid = bot.portfolioId
        val side = OrderSide.of(setup.side)
        var objection = if (RULES.getValue(pid).filtered) trendObjection(setup.side) else null
        if (objection == null && !news.allows(side)) {
            objection = "the news points the other way"
            news.record(pid, "Wanted to go ${way(setup.side)}, stopped by the news")
        }
        if (objection == null && costInR(price.toDouble(), setup.stop) > MAX_COST_R) objection = "fees would eat too much of it"
        if (objection != null) {
            intents[pid] = "Skipped a signal: $objection"
            return false
        }
        val size = BigDecimal(news.sizing(bot.genome.newsSensitivity, side).toString())
        val fill = bot.entryTicket(setup, price, broker, ts, size)?.let(broker::submit) ?: return false
        bot.startTrail(setup, fill.price)
        positionEntryTs.remove(pid)
        noteFill(fill)
        news.record(pid, "Opened ${way(setup.side)} ${plain(fill.qty)} $COIN at ${money(fill.price)}")
        return true
    }

    /** What a bot without a position is looking for, in words for its card. */
    private fun waitingText(pid: String): String {
        val minutes = RULES.getValue(pid).sec / 60
        val every = if (minutes == 60) "hour" else "$minutes min"
        val base = base?.takeIf { it.size > 0 }
        fun whole(v: Double) = "%,.0f".format(Locale.US, v)
        when (pid) {
            "comp_orb" -> {
                val (high, low) = base?.let { b -> openingRange(b, bot(pid).ruleGenes.getValue("lookback").toInt()).let { it.first.last() to it.second.last() } } ?: (Double.NaN to Double.NaN)
                return if (high.isNaN()) "Waits for the range from 13:30 UTC" else "Watches $${whole(low)} to $${whole(high)} every $every"
            }
            "comp_vwap" -> base?.every(RULES.getValue(pid).sec)?.takeIf { it.size > 0 }?.let { return "Waits for a stretch from $${whole(sessionMean(it).last())}" }
        }
        val what = when (pid) { "comp_agg" -> "a breakout"; "comp_cons" -> "an overreaction"; "comp_trail" -> "a new trend"; else -> "a setup" }
        return "Looks for $what every $every"
    }

    // --- Trades -----------------------------------------------------------------------------------------

    /** Carries out what the user does in the sixth seat. Returns null, or why it was not done, in words for the user. */
    fun tradeByHand(action: HandAction): String? = lock.withLock {
        val now = now()
        val fill = try {
            if (action != HandAction.Cancel && (paused || !marketOnline || !liveOrders)) throw OrderRefused(if (paused) "Prices are paused. Resume them to trade" else "There is no live price right now")
            when (action) {
                is HandAction.Open -> you.open(broker, action.order, now)
                is HandAction.Close -> you.close(broker, action.percent, now)
                is HandAction.Levels -> { you.moveLevels(broker, action.stop, action.target, now); null }
                HandAction.Cancel -> { you.cancel(broker); null }
            }
        } catch (refused: OrderRefused) {
            return refused.message
        }
        fill?.let(::noteFill)
        harvest()
        savedAt = 0.0 // saved with the next step
        publish()
        null
    }

    /** Takes the new trades over from the exchange. The caller holds the lock. */
    private fun harvest() {
        val new = broker.fills.filter { it.seq > harvested }
        if (new.isEmpty()) return
        harvested = new.last().seq
        closedSinceEvolve += new.count { it.isClosing && it.portfolioId != YOU } // evolution learns from the bots only
        fillRecords = (fillRecords + new).takeLast(KEPT_FILLS)
        unsaved = unsaved + new
    }

    /** Writes new trades down, without holding up the market. */
    private fun saveFills() {
        val fills = lock.withLock { harvest(); unsaved.also { unsaved = emptyList() } }
        if (fills.isNotEmpty()) try { storage.recordFills(fills, seats.associate { it.portfolioId to it.title }) } catch (e: Exception) { report("${fills.size} trades were not written down", e) }
    }

    /** Every trade there ever was, as a CSV file, and how many. */
    fun journal(): Pair<String, Int> { saveFills(); return storage.journal() }

    /** All six seats start again with their first cash. Settings, trades and generations stay. */
    fun resetAccounts() = lock.withLock {
        for (seat in seats) {
            seat.portfolio.reset()
            seat.trailDistance = ZERO
            seat.bestPrice = ZERO
        }
        listOf(broker.stops, broker.targets, broker.pending).forEach { it.clear() }
        positionEntryTs.clear()
        restUntil.clear()
        savedAt = 0.0
        publish()
    }

    // --- Evolution ------------------------------------------------------------------------------------------

    private fun evolutionIsDue() = autoEvolve && (evolveClock >= evolveEverySec || evolveClock >= EVOLVE_PAUSE_SEC && closedSinceEvolve >= TRADES_PER_EVOLUTION)

    /** Reviews the settings of all bots beside the live market. False when that is already going on. */
    fun evolveNow(): Boolean = begin("evolution", ::evolve).also { publish() }

    private fun evolve() {
        val (history, genes) = lock.withLock { Candles.of(book.closed) to bots.associate { it.portfolioId to it.genome.genes } }
        val proposals = genes.mapValues { (pid, own) -> if (isStopped) return else Evolution.propose(pid, own, history) }
        val (generation, records) = lock.withLock {
            if (isStopped) return
            Evolution.nextGeneration(bots, proposals).also { (generation, records) ->
                evolveClock = 0.0
                closedSinceEvolve = 0
                val improved = records.filter { it.plan.changed.isNotEmpty() }.joinToString { it.name }
                evolutions = (evolutions + EvolutionEvent(now(), generation, if (improved.isEmpty()) "No better settings found, all kept" else "Better settings for $improved")).takeLast(SHOWN_EVOLUTIONS)
                savedAt = 0.0
                publish()
            }
        }
        storage.saveGeneration(generation, records)
    }

    fun toggleAutoEvolve() = lock.withLock { autoEvolve = !autoEvolve; publish() }
    fun evolveEvery(seconds: Int) = lock.withLock { evolveEverySec = max(60, seconds); publish() }

    // --- News ---------------------------------------------------------------------------------------------------

    /** Fetches and reads the news beside the live market. False when that is already going on. */
    fun refreshNews(): Boolean {
        newsAt = now()
        return begin("news") { news.refresh { isStopped || asleep }; publish() }.also { publish() }
    }

    /** Tells the news in another language from now on, and has those on the screen read again in it. */
    fun speak(language: String) {
        if (news.speak(language)) begin("words") { news.retell { isStopped }; publish() }
        publish()
    }

    // --- The session ----------------------------------------------------------------------------------------------

    /** Saves what is needed to go on from here. */
    fun saveSession(): Boolean {
        savedAt = now()
        val snapshot = lock.withLock { harvest(); snapshotOf(this) }
        return try { storage.saveSession(snapshot); true } catch (e: Exception) { report("The session was not saved", e); false }
    }

    /** What to save again to put back the session this start began with ("Close without saving"): it was saved every minute, so not saving at the end would still keep nearly everything. */
    fun launchSession(): Map<String, Any?>? = launchSnapshot?.entries?.associate { (k, v) -> k.toString() to v }
}
