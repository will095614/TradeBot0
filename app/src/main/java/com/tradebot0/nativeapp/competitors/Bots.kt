package com.tradebot0.nativeapp.competitors

import com.tradebot0.nativeapp.arena.BrokerSim
import com.tradebot0.nativeapp.arena.CENT
import com.tradebot0.nativeapp.arena.EXACT
import com.tradebot0.nativeapp.arena.ExecutionReason
import com.tradebot0.nativeapp.arena.NO_CASH
import com.tradebot0.nativeapp.arena.ONE
import com.tradebot0.nativeapp.arena.OrderSide
import com.tradebot0.nativeapp.arena.OrderTicket
import com.tradebot0.nativeapp.arena.OrderType
import com.tradebot0.nativeapp.arena.Portfolio
import com.tradebot0.nativeapp.arena.RiskGuard
import com.tradebot0.nativeapp.arena.ZERO
import com.tradebot0.nativeapp.arena.cents
import com.tradebot0.nativeapp.arena.usable
import java.math.BigDecimal
import java.math.RoundingMode

/* The five bots: what they have in common, who they are, how large they trade and what they may borrow. When they
 * trade is in Signals.kt. */

val START_CASH = BigDecimal("100000.00")
val RULE_GENES = listOf("lookback", "entry_level", "stop_atr", "exit_atr")

/** A stop closer than this, or than 0.1% of the price, counts as this far away. */
private val SMALLEST_STOP = BigDecimal("2.00")

/**
 * The settings of one bot.
 *
 * Size, risk and leverage belong to the bot and never evolve. The four rule genes mean what the bot's rule in Signals.kt
 * says they mean; a missing one stands for the rule's default. Evolution moves only those, inside the ranges of the rule.
 */
data class Genome(
    val positionRatio: BigDecimal = BigDecimal("0.40"), // largest position, as a share of the equity
    val riskPerTrade: BigDecimal = BigDecimal("0.015"), // what a trade may lose, as a share of the equity
    val leverage: BigDecimal = BigDecimal("1.0"),
    val newsSensitivity: Double = 0.5, // how much the news change the size of a trade: 0 not at all, 1 fully
    val genes: Genes = emptyMap(),
    val generation: Int = 1,
) {
    /** Refuses settings that make no sense instead of trading on them. */
    init {
        require(positionRatio.toDouble() in 0.2..0.75 && riskPerTrade.toDouble() in 0.008..0.03 && leverage.toDouble() in 1.0..5.0) { "Genome out of range: $positionRatio, $riskPerTrade, $leverage" }
        require(newsSensitivity in 0.0..1.0 && generation >= 1 && genes.values.all { it in 0.0..1000.0 }) { "Genome out of range: $newsSensitivity, $generation, $genes" }
    }
}

/** What the engine needs of every seat, bot or user. */
interface Seat {
    val portfolioId: String
    val title: String
    val portfolio: Portfolio
    var genome: Genome
    val maxPositionRatio: BigDecimal

    /** How far behind the best price so far the stop of the open position follows. 0: it does not. */
    var trailDistance: BigDecimal
    var bestPrice: BigDecimal
}

/** One bot. When to trade is decided by its rule in Signals.kt; this class turns that into orders. */
class Bot(override val portfolioId: String, override val title: String, override var genome: Genome, initialCash: BigDecimal = START_CASH) : Seat {
    override val portfolio = Portfolio(portfolioId, title, initialCash, genome.leverage)
    override var trailDistance: BigDecimal = ZERO
    override var bestPrice: BigDecimal = ZERO
    override val maxPositionRatio: BigDecimal get() = genome.positionRatio

    /** The rule settings in force, defaults filled in. */
    val ruleGenes: Genes get() = genesOf(portfolioId, genome.genes)

    /** Takes over new settings. The account goes on. A bot that was stopped after a 15% loss may trade again. */
    fun startGeneration(next: Genome) {
        val p = portfolio
        genome = next
        p.leverage = next.leverage
        p.metrics = null
        if (p.totalEquity.signum() > 0 && (p.isTripped || p.maxDrawdownPct >= RiskGuard.MAX_DRAWDOWN_PCT)) {
            p.isTripped = false
            p.maxDrawdownPct = NO_CASH
            p.peakEquity = p.totalEquity
        }
    }

    // --- Orders -------------------------------------------------------------------------

    /** Closes the whole position at the price now. null when there is none. */
    fun exitTicket(ts: Double): OrderTicket? = if (portfolio.direction == 0) null else OrderTicket(
        portfolioId = portfolioId, side = OrderSide.of(-portfolio.direction), type = OrderType.MARKET, qty = portfolio.positionQty,
        reason = ExecutionReason.SIGNAL_EXIT, timestamp = ts,
    )

    /** The order for a setup. null when the bot is stopped, has a position, or no sensible order fits. */
    fun entryTicket(setup: Setup, price: BigDecimal, broker: BrokerSim, ts: Double, newsSize: BigDecimal = ONE): OrderTicket? {
        val p = portfolio
        if (p.isTripped || p.direction != 0 || !usable(price)) return null
        val side = OrderSide.of(setup.side)
        val way = BigDecimal(setup.side)
        val stop = cents(price - way * BigDecimal(setup.stop.toString()))
        val target = setup.target?.let { maxOf(CENT, cents(price + way * BigDecimal(it.toString()))) }
        if (stop.signum() <= 0 || stop.compareTo(price) == 0 || target != null && target.compareTo(price) == 0) return null
        val qty = size(price, stop, broker, side, newsSize)
        return if (qty.signum() <= 0) null else OrderTicket(
            portfolioId = portfolioId, side = side, type = OrderType.MARKET, qty = qty, stopLoss = stop, takeProfit = target,
            reason = ExecutionReason.SIGNAL_ENTRY, timestamp = ts,
        )
    }

    /**
     * How much to trade: what may be lost at the stop, up to the largest position and to what the cash pays for. The news
     * change only the first, so they never push a trade past the limits.
     */
    private fun size(price: BigDecimal, stop: BigDecimal, broker: BrokerSim, side: OrderSide, newsSize: BigDecimal): BigDecimal {
        val p = portfolio
        val equity = p.totalEquity
        if (equity.signum() <= 0 || p.cash.signum() <= 0) return ZERO
        fun down(value: BigDecimal) = value.setScale(4, RoundingMode.DOWN)

        val nearest = minOf(SMALLEST_STOP, maxOf(CENT, (price * BigDecimal("0.001")).setScale(2, RoundingMode.HALF_EVEN)))
        val news = maxOf(BigDecimal("0.5"), minOf(BigDecimal("1.5"), newsSize))
        val byRisk = down((equity * genome.riskPerTrade * news).divide(maxOf(nearest, (price - stop).abs()), EXACT))
        val largest = equity * genome.positionRatio
        var byCap = down(largest.divide(price, EXACT))
        if (byCap.signum() <= 0) return ZERO
        var fill = cents(price)
        if (broker.hasSlippage) {
            fill = broker.priceWithSlippage(side, OrderType.MARKET, byCap, price, broker.currentAtr)
            byCap = minOf(byCap, down((largest * RiskGuard.CAP_ROOM).divide(fill, EXACT)))
        }
        val byCash = down(p.cash.divide(fill * (ONE.divide(p.effectiveLeverage, EXACT) + p.feeRate), EXACT))
        var qty = minOf(byRisk, byCap, byCash)
        while (qty.signum() > 0 && cents(cents(qty * fill).divide(p.effectiveLeverage, EXACT)) + cents(qty * fill * p.feeRate) > p.cash) {
            qty -= STEP // margin and fee are rounded, which can cost a cent too much
        }
        return maxOf(ZERO, qty)
    }

    // --- The stop ---------------------------------------------------------------------------

    /** Remembers how far behind the best price the stop of a new position follows. */
    fun startTrail(setup: Setup, fillPrice: BigDecimal) {
        trailDistance = setup.trail?.let { BigDecimal(it.toString()) } ?: ZERO
        bestPrice = fillPrice
    }

    /** Moves the stop behind the best price so far. Returns true when it moved. */
    fun followPrice(broker: BrokerSim, price: BigDecimal, ts: Double): Boolean {
        val way = portfolio.direction
        if (trailDistance.signum() <= 0 || way == 0) return false
        val best = if (bestPrice.signum() > 0) bestPrice else portfolio.avgEntryPrice
        bestPrice = if (way > 0) maxOf(best, price) else minOf(best, price)
        return tightenStop(broker, if (way > 0) bestPrice - trailDistance else bestPrice + trailDistance, ts)
    }

    /** Moves the stop to `level` if that is closer to the price. A stop never moves back. */
    fun tightenStop(broker: BrokerSim, level: BigDecimal, ts: Double): Boolean {
        val way = portfolio.direction
        val now = broker.stops[portfolioId]
        if (way == 0) return false
        val at = maxOf(CENT, level.setScale(2, RoundingMode.HALF_EVEN))
        if (now != null && (at - now.price!!).signum() * way <= 0) return false
        broker.setExit(portfolioId, at, ts, ExecutionReason.TRAILING_STOP)
        return true
    }

    companion object {
        private val STEP = BigDecimal("0.0001")

        private fun genome(ratio: String, risk: String, leverage: String, news: Double) = Genome(BigDecimal(ratio), BigDecimal(risk), BigDecimal(leverage), news)

        /** A new set of the five. */
        fun all(cash: BigDecimal = START_CASH): List<Bot> = listOf(
            // Momentum breakout on 30-minute candles. Enters when a candle closes beyond the range of the last 30 while the
            // market moves in a straight line, and lets the trade run: no target, the stop follows the best price.
            Bot("comp_agg", "Aggressive", genome("0.70", "0.025", "3.0", 0.8), cash),
            // Reversal after an overreaction, on 1-hour candles. Waits for a two-day move that is large for the current market
            // and trades the other way once a candle closes against it. Fixed target, out after 48 hours.
            Bot("comp_cons", "Conservative", genome("0.25", "0.010", "1.0", 0.3), cash),
            // Trend following on 1-hour candles. Enters when the fast average crosses the slow one. No target: after each closed
            // hour the stop follows the slow average and never moves back.
            Bot("comp_trail", "Trailing Guard", genome("0.40", "0.015", "2.0", 0.5), cash),
            // Opening range breakout on 15-minute candles. Takes the range of the first hour after the US open (13:30-14:30 UTC)
            // and trades a clear close beyond it in the direction of the hourly trend. Fixed target, out after 24 hours.
            Bot("comp_orb", "ORB Breakout", genome("0.45", "0.015", "2.5", 1.0), cash),
            // Return to the session mean, on 30-minute candles. When the price is stretched far from its average since 00:00 UTC
            // and turns back, trades towards that average. Out after 12 hours.
            Bot("comp_vwap", "Session Mean", genome("0.50", "0.018", "1.0", 0.3), cash),
        )
    }
}
