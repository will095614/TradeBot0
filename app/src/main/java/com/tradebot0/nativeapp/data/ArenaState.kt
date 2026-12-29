package com.tradebot0.nativeapp.data

import com.tradebot0.nativeapp.arena.ExecutionReason
import com.tradebot0.nativeapp.arena.FillEvent
import com.tradebot0.nativeapp.arena.Leaderboard
import com.tradebot0.nativeapp.arena.Standing
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.arena.rounded
import com.tradebot0.nativeapp.competitors.Bot
import com.tradebot0.nativeapp.competitors.CHOP_LEVEL
import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.competitors.RULES
import com.tradebot0.nativeapp.competitors.Seat
import com.tradebot0.nativeapp.intelligence.AiStatus
import com.tradebot0.nativeapp.intelligence.Direction
import com.tradebot0.nativeapp.intelligence.StoryView
import java.math.BigDecimal
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.floor
import kotlin.math.max

/* What the screen shows, built from the engine once a second. Nothing in it is changed later, so it can be read without
 * the engine's lock. */

private const val CURVE_POINTS = 60
private const val SHOWN_FILLS = 60
private const val ACTIVITY_STEPS = 12
private const val ACTIVITY_STEP_SEC = 300

data class QuoteView(val price: Double = 0.0, val bid: Double = 0.0, val ask: Double = 0.0, val high: Double = 0.0, val low: Double = 0.0, val changePct: Double = 0.0)

/** How the market moves, and how much of the bots' equity is at work. */
data class MarketView(val rsi: Double = 50.0, val swing: Double = 0.0, val straightness: Double? = null, val straightEnough: Double = CHOP_LEVEL, val leverageUsed: Double = 0.0)

/** The limit order of the user that is still waiting. */
data class WaitingOrder(val side: Int, val qty: Double, val price: Double, val stop: Double?, val target: Double?, val leverage: Double, val placedAt: Double)

/** What every seat shows, bot or user: account, open position and results. */
data class SeatView(
    val id: String, val equity: Double, val cash: Double, val curve: List<Double>, val roiPct: Double, val side: Int, val qty: Double, val entry: Double, val openedAt: Double?,
    val unrealized: Double, val stop: Double?, val target: Double?, val leverage: Double, val closedTrades: Int, val winRatePct: Double, val maxDdPct: Double,
    val sharpe: Double, val fitness: Double, val stopped: Boolean,
    // Only bots have these: the settings that evolve, and what they wait for.
    val generation: Int = 1, val intent: String = "", val settings: Map<String, Double> = emptyMap(),
    // Only the user has this.
    val order: WaitingOrder? = null,
)

/** One trade as the screen shows it. */
data class FillView(val seq: Long, val ts: Double, val seat: String, val isEntry: Boolean, val side: Int, val qty: Double, val price: Double, val pnl: Double, val reason: ExecutionReason) {
    val time: String get() = SimpleDateFormat("HH:mm", Locale.US).format(Date((ts * 1000).toLong()))
}

data class EvolutionEvent(val ts: Double, val toGen: Int, val summary: String)

data class EvolutionView(val enabled: Boolean = true, val everySec: Int = 21600, val nextSec: Int = 21600, val nextTrades: Int = 30, val running: Boolean = false, val events: List<EvolutionEvent> = emptyList())

data class ArenaState(
    val paused: Boolean, val online: Boolean, val bootstrapped: Boolean, val trading: Boolean, val generation: Int, val quote: QuoteView, val market: MarketView,
    val bots: List<SeatView>, val you: SeatView, val fills: List<FillView>, val activity: Map<String, List<Int>>, val candles: Map<Int, List<Candle>>,
    val direction: Direction, val stories: List<StoryView>, val ai: AiStatus, val evolution: EvolutionView,
)

/** The equity at evenly spaced moments from the first to the last. */
private fun curve(seat: Seat): List<Double> {
    val history = seat.portfolio.equityHistory
    if (history.size <= CURVE_POINTS) return history.map { it.equity.toDouble() }
    val first = history.first().ts
    val step = (history.last().ts - first) / (CURVE_POINTS - 1)
    var at = 0
    return List(CURVE_POINTS - 1) { i ->
        while (at + 1 < history.size && history[at + 1].ts <= first + step * i) at++
        history[at].equity.toDouble()
    } + history.last().equity.toDouble()
}

private fun seatView(engine: LiveEngine, seat: Seat, s: Standing): SeatView {
    val p = seat.portfolio
    val id = seat.portfolioId
    val held = p.direction != 0
    val view = SeatView(
        id = id, equity = s.equity.toDouble(), cash = p.cash.toDouble(), curve = curve(seat), roiPct = s.roiPct.toDouble(), side = p.direction, qty = p.positionQty.toDouble(),
        entry = p.avgEntryPrice.toDouble(), openedAt = if (held) engine.positionEntryTs[id] else null, unrealized = p.unrealizedPnl.toDouble(),
        stop = engine.broker.stops[id]?.price?.toDouble(), target = engine.broker.targets[id]?.price?.toDouble(), leverage = seat.genome.leverage.toDouble(),
        closedTrades = s.closedTrades, winRatePct = s.winRatePct.toDouble(), maxDdPct = s.maxDrawdownPct.toDouble(), sharpe = s.sharpe, fitness = s.fitness, stopped = p.isTripped,
    )
    if (seat is Bot) {
        val genes = RULES.getValue(id).genes
        return view.copy(
            generation = seat.genome.generation, intent = engine.intents[id] ?: "",
            settings = mapOf("leverage" to view.leverage, "position_ratio_pct" to rounded(seat.genome.positionRatio.toDouble() * 100, 2)) + seat.ruleGenes.map { (name, v) -> genes.getValue(name).shownAs to rounded(v, 3) },
        )
    }
    val order = engine.you.waiting(engine.broker) ?: return view
    return view.copy(order = WaitingOrder(order.side.way, order.qty.toDouble(), order.price!!.toDouble(), order.stopLoss?.toDouble(), order.takeProfit?.toDouble(), view.leverage, order.timestamp))
}

private fun fillView(f: FillEvent) =
    FillView(f.seq, f.timestamp, f.portfolioId, !f.isClosing, if ("SHORT" in f.actionLabel) -1 else 1, f.qty.toDouble(), f.price.toDouble(), if (f.isClosing) f.realizedPnl.toDouble() else 0.0, f.reason)

/** Trades of the last hour of each seat that traded, counted in steps of five minutes. */
internal fun activity(fills: List<FillEvent>, now: Double): Map<String, List<Int>> {
    val end = floor(now / ACTIVITY_STEP_SEC)
    val counts = HashMap<String, MutableList<Int>>()
    for (f in fills) {
        val step = ACTIVITY_STEPS - 1 - (end - floor(f.timestamp / ACTIVITY_STEP_SEC)).toInt()
        if (step in 0 until ACTIVITY_STEPS) counts.getOrPut(f.portfolioId) { MutableList(ACTIVITY_STEPS) { 0 } }[step]++
    }
    return counts
}

/** Everything the screen shows. The caller holds the engine's lock. */
internal fun stateOf(engine: LiveEngine): ArenaState {
    val q = engine.quote
    val accounts = engine.bots.map { it.portfolio }
    val equity = accounts.sumOf { it.totalEquity.toDouble() }
    val price: BigDecimal = engine.broker.currentPrice
    val atWork = accounts.sumOf { (it.positionQty * if (price.signum() > 0) price else it.avgEntryPrice).toDouble() }
    val book = engine.book
    return ArenaState(
        paused = engine.paused, online = engine.marketOnline, bootstrapped = engine.isBootstrapped, trading = engine.liveOrders, generation = engine.generation,
        quote = if (q == null) QuoteView() else QuoteView(q.price.toDouble(), q.bid.toDouble(), q.ask.toDouble(), q.high24h.toDouble(), q.low24h.toDouble(), q.change24hPct.toDouble()),
        market = MarketView(rounded(book.rsi, 2), rounded(book.swing, 2), book.straightness?.let { rounded(it, 4) }, CHOP_LEVEL, if (equity > 0.0) rounded(atWork / equity, 3) else 0.0),
        bots = Leaderboard.rank(accounts).map { s -> seatView(engine, engine.bots.first { it.portfolioId == s.portfolioId }, s) },
        you = seatView(engine, engine.you, Leaderboard.rank(listOf(engine.you.portfolio)).first()),
        fills = engine.fillRecords.takeLast(SHOWN_FILLS).asReversed().map(::fillView),
        activity = activity(engine.fillRecords, now()),
        candles = book.charts(),
        direction = engine.news.direction(), stories = engine.news.shown, ai = engine.news.aiStatus(engine.readingNews),
        evolution = EvolutionView(
            engine.autoEvolve, engine.evolveEverySec, max(0.0, engine.evolveEverySec - engine.evolveClock).toInt(), max(0, TRADES_PER_EVOLUTION - engine.closedSinceEvolve),
            engine.evolving, engine.evolutions,
        ),
    )
}

/** Whether a seat belongs to the user. */
val SeatView.isYou: Boolean get() = id == YOU
