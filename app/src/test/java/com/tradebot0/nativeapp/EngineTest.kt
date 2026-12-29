package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.arena.FillEvent
import com.tradebot0.nativeapp.arena.GenerationRecord
import com.tradebot0.nativeapp.arena.HandOrder
import com.tradebot0.nativeapp.competitors.Setup
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.data.HandAction
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.LiveEngine
import com.tradebot0.nativeapp.data.LiveQuote
import com.tradebot0.nativeapp.data.Storage
import com.tradebot0.nativeapp.data.now
import com.tradebot0.nativeapp.intelligence.GeminiClient
import com.tradebot0.nativeapp.intelligence.NewsCollector
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigDecimal

/** Keeps everything in memory. The session goes through its text, as in the real database. */
class MemoryStorage : Storage {
    val fills = LinkedHashMap<Long, FillEvent>()
    var session: String? = null
    var closed = false
    override fun recordFills(fills: List<FillEvent>, names: Map<String, String>) { check(!closed); fills.forEach { this.fills[it.seq] = it } }
    override fun lastFillSeq() = fills.keys.maxOrNull() ?: 0
    override fun journal() = fills.values.joinToString("\n") { it.actionLabel } to fills.size
    override fun saveGeneration(generation: Int, records: List<GenerationRecord>) = Unit
    override fun saveSession(snapshot: Map<String, Any?>) { check(!closed); session = Json.write(snapshot) }
    override fun loadSession() = session?.let { Json.parse(it) as Map<*, *> }
    override fun clearSession() { session = null }
    override fun close() { closed = true }
}

class EngineTest {
    private var state: ArenaState? = null
    private fun engine(storage: Storage = MemoryStorage()) = LiveEngine(storage, null, GeminiClient(FakeHttp()), NewsCollector(null)) { state = it }

    /** One second at this price, as the live loop would take it. */
    private fun LiveEngine.at(price: Int, ts: Double = now()) {
        val hear = LiveEngine::class.java.getDeclaredMethod("hear", LiveQuote::class.java).apply { isAccessible = true }
        val p = BigDecimal("$price.00")
        hear.invoke(this, LiveQuote(p, p - BigDecimal("0.05"), p + BigDecimal("0.05"), p, p, BigDecimal.ONE, "Test", ts))
        step(ts)
    }

    /** An engine that trades, without its threads. */
    private fun trading(storage: Storage = MemoryStorage()) = engine(storage).apply {
        LiveEngine::class.java.getDeclaredField("isBootstrapped").apply { isAccessible = true }.setBoolean(this, true)
        startTrading()
        at(3000)
    }

    @Test
    fun `the user trades by hand from joining to closing`() {
        val e = trading()
        assertNull(e.tradeByHand(HandAction.Open(HandOrder(1, 5.0, 2, stop = 2950.0, target = 3100.0))))
        assertEquals(listOf(1.0, 5.0, 2950.0, 3100.0), state!!.you.let { listOf(it.side.toDouble(), it.qty, it.stop!!, it.target!!) })
        assertEquals("Close your position first", e.tradeByHand(HandAction.Open(HandOrder(1, 1.0, 1))))
        assertEquals("The stop has to be below the price now", e.tradeByHand(HandAction.Levels(3050.0, null)))
        assertNull(e.tradeByHand(HandAction.Levels(2980.0, null)))
        assertNull(state!!.you.target)
        assertNull(e.tradeByHand(HandAction.Close(50)))
        assertEquals(2.5, state!!.you.qty, 0.0)
        e.at(2970) // through the stop
        assertEquals(0, state!!.you.side)
        assertEquals(3, state!!.fills.size)
        assertEquals(0, e.closedSinceEvolve) // evolution learns from the bots only
        e.stop(save = false)
    }

    @Test
    fun `a limit order waits, survives a restart and fills`() {
        val storage = MemoryStorage()
        val e = trading(storage)
        assertNull(e.tradeByHand(HandAction.Open(HandOrder(1, 2.0, 1, limit = 2900.0, stop = 2850.0))))
        assertEquals(2900.0, state!!.you.order!!.price, 0.0)
        e.stop(save = true)
        assertTrue(storage.closed)
        storage.closed = false
        val again = trading(storage)
        assertEquals(2900.0, state!!.you.order!!.price, 0.0)
        again.at(2890)
        assertNull(state!!.you.order)
        assertEquals(listOf(1.0, 2.0, 2850.0), state!!.you.let { listOf(it.side.toDouble(), it.qty, it.stop!!) })
        again.stop(save = true)
    }

    @Test
    fun `a session comes back to the cent`() {
        val storage = MemoryStorage()
        val e = trading(storage)
        val now = now()
        for (bot in e.bots) assertTrue(bot.portfolioId, e.openPosition(bot, Setup(1, 50.0, if (bot.portfolioId in setOf("comp_agg", "comp_trail")) null else 100.0, if (bot.portfolioId == "comp_agg") 80.0 else null), BigDecimal("3000.00"), now))
        e.at(3010)
        e.at(3021)
        val before = state!!
        e.stop(save = true)
        storage.closed = false
        val again = engine(storage)
        again.publish()
        val after = state!!
        assertEquals(before.bots.map { it.copy(intent = "") }, after.bots.map { it.copy(intent = "") })
        assertEquals(before.fills, after.fills)
        assertTrue(after.bots.first { it.id == "comp_agg" }.stop!! > 2940.0)
        assertEquals(e.bots.map { it.trailDistance }, again.bots.map { it.trailDistance })
        again.stop(save = false)
    }

    @Test
    fun `a damaged session changes nothing`() {
        for (bad in listOf("""{"seats": [{"portfolio_id": "comp_agg", "cash": "x"}]}""", """{"seats": [7]}""", "{}")) {
            val storage = MemoryStorage().apply { session = bad }
            val e = engine(storage)
            assertTrue(e.seats.all { it.portfolio.cash.compareTo(BigDecimal("100000")) == 0 })
            e.stop(save = false)
        }
    }

    @Test
    fun `nothing trades without a fresh price, while paused, or before the arena shows`() {
        val e = engine()
        assertEquals("There is no live price right now", e.tradeByHand(HandAction.Open(HandOrder(1, 1.0, 1))))
        e.at(3000)
        assertTrue(state!!.online)
        assertEquals("There is no live price right now", e.tradeByHand(HandAction.Open(HandOrder(1, 1.0, 1))))
        e.step(now() + 60)
        assertFalse(state!!.online)
        val t = trading()
        t.togglePause()
        assertEquals("Prices are paused. Resume them to trade", t.tradeByHand(HandAction.Open(HandOrder(1, 1.0, 1))))
        assertNull("a waiting order can always be taken back", t.tradeByHand(HandAction.Cancel))
        listOf(e, t).forEach { it.stop(save = false) }
    }

    @Test
    fun `reset gives everybody the first cash again`() {
        val e = trading()
        e.tradeByHand(HandAction.Open(HandOrder(-1, 5.0, 3, stop = 3050.0)))
        e.resetAccounts()
        assertEquals(100000.0, state!!.you.equity, 0.0)
        assertTrue(e.broker.stops.isEmpty())
        assertNotNull(state!!.fills.single())
        e.stop(save = false)
    }
}
