package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.arena.BrokerSim
import com.tradebot0.nativeapp.arena.HandOrder
import com.tradebot0.nativeapp.arena.Leaderboard
import com.tradebot0.nativeapp.arena.ManualSeat
import com.tradebot0.nativeapp.arena.OrderRefused
import com.tradebot0.nativeapp.competitors.Bot
import com.tradebot0.nativeapp.competitors.START_CASH
import com.tradebot0.nativeapp.competitors.Seat
import com.tradebot0.nativeapp.competitors.Setup
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import org.junit.Assert.assertEquals
import org.junit.Test
import java.math.BigDecimal

/** Thousands of random orders and prices leave the same balances, to the cent, as on Windows. */
class ExchangeTest {
    private fun plain(v: BigDecimal) = v.stripTrailingZeros().toPlainString().let { if (v.signum() == 0) "0" else it }

    /** Numbers as text, in whatever way they are written there. */
    private fun same(what: String, wanted: Any?, found: BigDecimal?) =
        assertEquals(what, (wanted as String?)?.let { plain(BigDecimal(it)) }, found?.let(::plain))

    private fun check(where: String, broker: BrokerSim, seats: List<Seat>, books: List<Any?>) = seats.zip(books).forEach { (seat, w) ->
        val p = seat.portfolio
        val at = "$where ${seat.portfolioId}"
        val found = listOf(0 to p.cash, 1 to p.positionQty, 3 to p.avgEntryPrice, 4 to p.marginLocked, 5 to p.realizedPnl, 6 to p.totalFeesPaid, 7 to p.peakEquity, 8 to p.maxDrawdownPct)
        found.forEach { (i, v) -> same("$at book $i", w.at(i), v) }
        assertEquals(at, w.at(2), p.positionSide.name)
        assertEquals(at, listOf(w.num(9).toInt(), w.num(10).toInt(), w.num(11).toInt()), listOf(p.winCount, p.lossCount, p.breakevenCount))
        assertEquals(at, w.at(12), p.isTripped)
        same("$at stop", w.at(13), broker.stops[seat.portfolioId]?.price)
        same("$at target", w.at(14), broker.targets[seat.portfolioId]?.price)
    }

    @Test
    fun `random trading leaves the same books`() = Golden.all.at("exchange").list().forEachIndexed { market, case ->
        val broker = BrokerSim(BigDecimal("0.0001"))
        val bots = Bot.all()
        val you = ManualSeat(START_CASH)
        val seats: List<Seat> = bots + you
        seats.forEach { broker.register(it.portfolio, it.maxPositionRatio) }
        fun decimal(v: Any?) = (v as String?)?.let(::BigDecimal)
        case.at("steps").list().forEachIndexed { n, op ->
            val where = "market $market step $n"
            val tick = op.at("tick")
            val price = decimal(tick.at(0))!!
            val ts = tick.num(4)
            broker.currentAtr = decimal(tick.at(5))!!
            val fills = broker.onTick(price, ts, decimal(tick.at(1)), decimal(tick.at(2)), decimal(tick.at(3)))
            val wanted = op.at("fills").list()
            assertEquals(where, wanted.map { listOf(it.at(0), it.at(1), it.at(6)) }, fills.map { listOf(it.portfolioId, it.actionLabel, it.reason.name) })
            wanted.zip(fills).forEach { (w, f) -> listOf(2 to f.qty, 3 to f.price, 4 to f.fee, 5 to f.realizedPnl).forEach { (i, v) -> same("$where fill $i", w.at(i), v) } }
            for (bot in bots) if (bot.portfolio.direction != 0) bot.followPrice(broker, price, ts)
            op.at("enter")?.let { e ->
                val bot = bots.first { it.portfolioId == e.at(0) }
                val setup = Setup(e.num(1).toInt(), e.num(2), e.at(3).number(), e.at(4).number())
                val fill = bot.entryTicket(setup, price, broker, ts, decimal(e.at(5))!!)?.let(broker::submit)
                fill?.let { bot.startTrail(setup, it.price) }
                same("$where entry", op.at("filled"), fill?.price)
            }
            op.at("exit")?.let { pid -> same("$where exit", op.at("filled"), bots.first { it.portfolioId == pid }.exitTicket(ts)?.let(broker::submit)?.price) }
            op.at("hand")?.let { hand ->
                val v = hand.at(1)
                val said = try {
                    when (hand.at(0)) {
                        "open" -> you.open(broker, HandOrder(v.num("side").toInt(), v.num("qty"), v.num("leverage").toInt(), v.at("limit").number(), v.at("stop").number(), v.at("target").number()), ts)
                        "levels" -> you.moveLevels(broker, v.num(0), v.num(1), ts)
                        "close" -> you.close(broker, v.number()!!.toInt(), ts)
                        else -> you.cancel(broker)
                    }
                    null
                } catch (e: OrderRefused) { e.message }
                assertEquals(where, op.at("said"), said)
            }
            if (op.at("generation") == true) bots.forEach { it.startGeneration(it.genome) }
            check(where, broker, seats, op.at("books").list())
            assertEquals(where, op.num("seq").toLong(), broker.lastSeq)
            assertEquals(where, op.num("waiting").toInt(), broker.pending.size)
        }
        val ranking = Leaderboard.rank(broker.portfolios.values)
        case.at("ranking").list().zip(ranking).forEach { (w, s) ->
            assertEquals(w.at(0), s.portfolioId)
            same("equity", w.at(1), s.equity)
            same("roi", w.at(2), s.roiPct)
            same("won", w.at(5), s.winRatePct)
            assertEquals(listOf(w.num(3), w.num(4), w.num(7)), listOf(s.sharpe, s.sortino, s.fitness))
            assertEquals(w.at(8), s.active)
        }
        assertEquals(case.num("curve").toInt(), you.portfolio.equityHistory.size)
    }
}
