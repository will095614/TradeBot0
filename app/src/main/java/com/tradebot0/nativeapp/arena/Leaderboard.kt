package com.tradebot0.nativeapp.arena

import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/** Rounds as Python does: to the nearest, and exact halves to the even digit. */
fun rounded(value: Double, places: Int): Double =
    if (value.isNaN() || value.isInfinite()) value else BigDecimal(value).setScale(places, RoundingMode.HALF_EVEN).toDouble()

/** One line of the ranking. */
data class Standing(
    val rank: Int,
    val portfolioId: String,
    val name: String,
    val equity: BigDecimal,
    val roiPct: BigDecimal,
    val maxDrawdownPct: BigDecimal,
    val sharpe: Double,
    val sortino: Double,
    val winRatePct: BigDecimal,
    val totalTrades: Int,
    val closedTrades: Int,
    val fitness: Double,
    val active: Boolean,
)

/** sortino is null as long as nothing was lost. */
class Metrics(internal val trades: Int, internal val at: Long, val sharpe: Double, val sortino: Double?)

/** Ranks the seats by equity, and measures what each made of the risk it took. */
object Leaderboard {
    // Sharpe and Sortino count one return for every 15 minutes and are stated per year (365 days x 96 of them).
    private const val PERIODS_PER_YEAR = 35040.0
    // Between two trades the curve moves on slowly, so its numbers are calculated once a minute.
    private const val KEPT_NANOS = 60_000_000_000L

    /** Average return against its spread, per year. null when there is no spread. */
    private fun ratio(mean: Double, spread: Double): Double? =
        if (spread > 1e-8) max(-25.0, min(25.0, rounded(mean / spread * sqrt(PERIODS_PER_YEAR), 2))) else null

    /** What the account gained or lost from one quarter of an hour to the next, as shares of the equity. */
    private fun returns(p: Portfolio): List<Double> {
        val last = LinkedHashMap<Double, Double>()
        for (point in p.equityHistory) last[floor(point.ts / SLOT_SEC)] = point.equity.toDouble()
        return last.values.zipWithNext().filter { (before, _) -> before > 0.0 }.map { (before, after) -> after / before - 1.0 }
    }

    fun metrics(p: Portfolio): Metrics {
        val now = System.nanoTime()
        p.metrics?.let { if (it.trades == p.totalFills && now - it.at < KEPT_NANOS) return it }
        val returns = returns(p)
        var sharpe = 0.0
        var sortino: Double? = 0.0
        if (returns.count { abs(it) > 1e-9 } >= 2) {
            val mean = returns.sum() / returns.size
            val losses = returns.filter { it < 0.0 }
            sharpe = ratio(mean, sqrt(returns.sumOf { (it - mean).pow(2) } / (returns.size - 1))) ?: 0.0
            sortino = if (losses.isEmpty()) null else ratio(mean, sqrt(losses.sumOf { it * it } / returns.size)) ?: sharpe
        }
        return Metrics(p.totalFills, now, sharpe, sortino).also { p.metrics = it }
    }

    /** Share of the decided trades that were won. Those that ended exactly even count for neither side. */
    fun winRate(p: Portfolio): BigDecimal {
        val decided = p.winCount + p.lossCount
        return if (decided > 0) cents(BigDecimal(p.winCount).divide(BigDecimal(decided), EXACT) * HUNDRED) else NO_CASH
    }

    /** One number for return and risk: deep drawdowns, very many trades and a tripped breaker cost points. */
    fun fitness(roi: Double, drawdown: Double, sharpe: Double, sortino: Double?, tripped: Boolean, closed: Int): Double {
        val churn = max(0.0, (closed - 50) / 100.0) * 1.5
        val fall = drawdown * 1.25 + (drawdown / 15.0).pow(2) * 2.0
        return rounded(roi * 2.0 + sharpe * 1.5 + (sortino ?: 0.0) - fall - churn - (if (tripped) 50.0 else 0.0), 2)
    }

    /** The seats from the richest to the poorest. Equal ones are sorted by fitness. */
    fun rank(portfolios: Collection<Portfolio>): List<Standing> = portfolios.map { p ->
        val m = metrics(p)
        Standing(
            0, p.id, p.name, p.totalEquity, p.roiPct, p.maxDrawdownPct, m.sharpe, m.sortino ?: 0.0, winRate(p), p.totalFills, p.closedTrades,
            fitness(p.roiPct.toDouble(), p.maxDrawdownPct.toDouble(), m.sharpe, m.sortino, p.isTripped, p.closedTrades), !p.isTripped,
        )
    }.sortedWith(
        compareByDescending<Standing> { it.equity }.thenByDescending { it.active }.thenByDescending { it.fitness }.thenByDescending { it.roiPct }.thenBy { it.maxDrawdownPct }
    ).mapIndexed { i, s -> s.copy(rank = i + 1) }
}
