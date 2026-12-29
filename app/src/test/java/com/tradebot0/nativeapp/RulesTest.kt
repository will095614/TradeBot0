package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.arena.Evolution
import com.tradebot0.nativeapp.competitors.Candles
import com.tradebot0.nativeapp.competitors.RULES
import com.tradebot0.nativeapp.competitors.TrendFilters
import com.tradebot0.nativeapp.competitors.backtest
import com.tradebot0.nativeapp.competitors.genesOf
import com.tradebot0.nativeapp.competitors.latestSetup
import com.tradebot0.nativeapp.competitors.openingRange
import com.tradebot0.nativeapp.competitors.sessionMean
import com.tradebot0.nativeapp.competitors.setups
import com.tradebot0.nativeapp.competitors.trendStop
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The five bots decide exactly as on Windows. */
class RulesTest {
    private val base = Candles.of(Golden.market)

    @Test
    fun `every rule asks for the same trades`() {
        for (pid in RULES.keys) for (case in Golden.all.at("rules", pid).list()) {
            val found = setups(pid, base, case.genes("genes")).toList()
            val wanted = case.at("setups").list()
            assertEquals(pid, wanted.size, found.size)
            assertTrue(pid, found.isNotEmpty())
            wanted.zip(found).forEach { (w, f) ->
                assertEquals(pid, w.num(0), f.first, 0.0)
                assertEquals(pid, w.num(1).toInt(), f.second.side)
                near("$pid stop", w.num(2), f.second.stop)
                assertEquals(pid, w.at(3) == null, f.second.target == null)
                f.second.target?.let { near("$pid target", w.num(3), it) }
                assertEquals(pid, w.at(4) == null, f.second.trail == null)
                f.second.trail?.let { near("$pid trail", w.num(4), it) }
            }
        }
    }

    @Test
    fun `backtests end with the same results`() {
        for (pid in RULES.keys) for (case in Golden.all.at("rules", pid).list()) {
            val found = backtest(pid, base, case.genes("genes"))
            val wanted = case.at("trades").list()
            assertEquals(pid, wanted.size, found.size)
            wanted.zip(found).forEach { (w, f) -> assertEquals(pid, w.num(0), f.at, 0.0); near(pid, w.num(1), f.r) }
        }
    }

    @Test
    fun `filters and levels are the same`() {
        val filters = TrendFilters(base, base.every(3600))
        listOf(1, -1).forEachIndexed { i, side -> assertEquals(Golden.all.str("filters", i), (0 until base.size).joinToString("") { if (filters.allow(side, it)) "1" else "0" }) }
        val hours = base.every(3600)
        Golden.all.at("trend_stop").list().zip(trendStop(hours, genesOf("comp_trail"), 1).takeLast(50)).forEach { (w, f) -> near("trend stop", w.number()!!, f) }
        Golden.all.at("session_mean").list().zip(sessionMean(base.every(1800)).takeLast(200)).forEach { (w, f) -> near("session mean", w.number()!!, f) }
        val (hi, lo) = openingRange(base, 60)
        Golden.all.at("range").list().zip((base.size - 300 until base.size).map { hi[it] - lo[it] }).forEach { (w, f) -> if (w == null) assertTrue(f.isNaN()) else near("range", w.number()!!, f) }
    }

    @Test
    fun `evolution tests the same variants and decides the same`() {
        var changed = 0
        for (case in Golden.all.at("evolution").list()) {
            val pid = case.str("pid")
            val rows = if (case.at("closes") != null) Golden.market(case.at("closes")) else Golden.market.take(case.num("days").toInt() * 96)
            val p = Evolution.propose(pid, case.genes("own"), Candles.of(rows))
            assertEquals(pid, case.str("note"), p.note)
            assertEquals(pid, case.genes("genes"), p.genes)
            assertEquals(pid, case.at("changed").list(), p.changed)
            assertEquals(pid, case.num("tested").toInt(), p.tested)
            if (p.changed.isNotEmpty()) changed++
        }
        assertTrue("some case has to change something", changed > 0)
    }

    @Test
    fun `a rule never sees the future`() {
        for (pid in RULES.keys) {
            val genes = genesOf(pid)
            val all = setups(pid, base, genes)
            for (close in all.keys.toList().takeLast(4)) {
                val known = Golden.market.take(((close - Golden.DAY) / 900).toInt())
                assertEquals(pid, all[close], latestSetup(pid, Candles.of(known), genes))
            }
        }
        val close = setups("comp_trail", base, genesOf("comp_trail")).keys.first()
        val early = Golden.market.take(((close - Golden.DAY) / 900).toInt() - 1) // 45 minutes into the hour
        assertNull(latestSetup("comp_trail", Candles.of(early), genesOf("comp_trail")))
    }
}
