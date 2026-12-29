package com.tradebot0.nativeapp.arena

import com.tradebot0.nativeapp.competitors.Bot
import com.tradebot0.nativeapp.competitors.Candles
import com.tradebot0.nativeapp.competitors.Genes
import com.tradebot0.nativeapp.competitors.RULES
import com.tradebot0.nativeapp.competitors.backtest
import com.tradebot0.nativeapp.competitors.genesOf
import java.math.BigDecimal
import java.math.MathContext
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/**
 * What a review of one bot found. changed: the genes that move, none when it keeps its settings. evidence: how it scored
 * and how many trades that was, for the log.
 */
class Proposal(val portfolioId: String, val genes: Genes, val changed: List<String>, val tested: Int, val note: String)

/** What one generation did to a bot, for the database. */
class GenerationRecord(val portfolioId: String, val name: String, val rank: Int, val roiPct: Double, val maxDdPct: Double, val sharpe: Double, val fitness: Double, val plan: Proposal)

/**
 * Evolution of the bots' settings.
 *
 * Each bot changes only its own rule. Variants near its present settings are replayed on the past 80 days, with the same
 * rules, filters and costs as in live trading. A variant replaces the present settings only if it scores clearly better on
 * the older 60% and again on the newer 40%, which played no part in choosing it. Otherwise nothing changes.
 */
object Evolution {
    private const val DAY = 86400.0
    private const val TEST_DAYS = 80 // past days every variant is replayed on
    private const val WARMUP_DAYS = 11 // candles before that, so the averages have settled
    private const val TRAIN_SHARE = 0.6 // the older part finds the variant, the newer part has to confirm it
    private const val MIN_TEST_DAYS = 30
    private const val MIN_TRADES = 10
    private const val MARGIN = 0.6 // how much better a variant must score, on both parts
    private const val VARIANTS = 6
    private const val SEED_SALT = 20261113

    /**
     * The variants depend only on the bot and the date of the newest candle. Evolving ten times a day therefore tests the
     * same few variants, instead of trying until one of them wins by luck.
     */
    fun seedFor(end: Double): Int = SEED_SALT + floor(end / DAY).toInt() * 97

    /** Average result per trade in R against its spread, growing with the number of trades. */
    fun score(results: List<Double>): Double {
        if (results.size < 2) return -9.0
        val mean = results.sum() / results.size
        return mean / (sqrt(results.sumOf { (it - mean).pow(2) } / results.size) + 0.5) * sqrt(results.size.toDouble())
    }

    /** Moves one or two genes by one or two steps, inside the ranges of the rule. */
    internal fun variant(pid: String, genes: Genes, rng: PythonRandom): Genes {
        val out = LinkedHashMap(genes)
        val count = rng.choice(listOf(1, 2))
        for (name in rng.sample(genes.keys.toList(), count)) {
            val g = RULES.getValue(pid).genes.getValue(name)
            out[name] = rounded(min(g.high, max(g.low, out.getValue(name) + rng.choice(listOf(-2, -1, 1, 2)) * g.step)), 4)
        }
        return out
    }

    /** Tests variants of one bot on past candles. Changes nothing itself. */
    fun propose(pid: String, own: Genes, history: Candles?): Proposal {
        val now = genesOf(pid, own)
        val end = if (history != null && history.size > 0) history.t.last() + history.sec else 0.0
        val begin = if (end > 0.0) max(end - TEST_DAYS * DAY, history!!.t[0] + WARMUP_DAYS * DAY) else 0.0
        if (history == null || end - begin < MIN_TEST_DAYS * DAY) return Proposal(pid, now, emptyList(), 0, "kept its settings (not enough price history to test changes)")
        val window = history.from(history.t.indexOfFirst { it >= begin - WARMUP_DAYS * DAY })
        val middle = begin + (end - begin) * TRAIN_SHARE

        fun results(genes: Genes): Pair<List<Double>, List<Double>> {
            val (older, newer) = backtest(pid, window, genes).filter { it.at >= begin }.partition { it.at < middle }
            return older.map { it.r } to newer.map { it.r }
        }

        val rng = PythonRandom(seedFor(end) + pid.sumOf { it.code })
        val variants = (List(VARIANTS) { variant(pid, now, rng) } + genesOf(pid)).distinct().filter { it != now }
        val (oldTrain, oldCheck) = results(now).let { score(it.first) to score(it.second) }

        class Found(val train: Double, val check: Double, val genes: Genes, val trades: Int)
        var best: Found? = null
        for (genes in variants) {
            val (train, check) = results(genes)
            val trades = train.size + check.size
            if (trades >= MIN_TRADES && score(train) > oldTrain + MARGIN && score(train) > (best?.train ?: Double.NEGATIVE_INFINITY)) best = Found(score(train), score(check), genes, trades)
        }
        if (best == null || best.check <= oldCheck + MARGIN) {
            val why = if (best == null) "none was clearly better" else "the best one failed on newer prices"
            return Proposal(pid, now, emptyList(), variants.size, "kept its settings (tested ${variants.size} variants, $why)")
        }
        val changed = now.keys.filter { now[it] != best.genes[it] }
        val moves = changed.joinToString { "${RULES.getValue(pid).genes.getValue(it).shownAs} ${short(now.getValue(it))} -> ${short(best.genes.getValue(it))}" }
        return Proposal(pid, best.genes, changed, variants.size, "changed $moves (better on older and newer prices, ${best.trades} test trades)")
    }

    private fun short(v: Double): String = BigDecimal(v).round(MathContext(6)).stripTrailingZeros().toPlainString()

    /** Every bot takes over what its review found. Returns the number of the new generation and one record for each bot, in the order of the ranking. */
    fun nextGeneration(bots: List<Bot>, proposals: Map<String, Proposal>): Pair<Int, List<GenerationRecord>> {
        val generation = bots.maxOf { it.genome.generation } + 1
        val records = Leaderboard.rank(bots.map { it.portfolio }).map { place ->
            val bot = bots.first { it.portfolioId == place.portfolioId }
            val plan = proposals.getValue(bot.portfolioId)
            bot.startGeneration(bot.genome.copy(generation = generation, genes = if (plan.changed.isEmpty()) bot.genome.genes else plan.genes))
            GenerationRecord(bot.portfolioId, bot.title, place.rank, place.roiPct.toDouble(), place.maxDrawdownPct.toDouble(), place.sharpe, place.fitness, plan)
        }
        return generation to records
    }
}
