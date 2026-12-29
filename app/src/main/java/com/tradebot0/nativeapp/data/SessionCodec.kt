package com.tradebot0.nativeapp.data

import com.tradebot0.nativeapp.arena.EquityPoint
import com.tradebot0.nativeapp.arena.ExecutionReason
import com.tradebot0.nativeapp.arena.FillEvent
import com.tradebot0.nativeapp.arena.NO_CASH
import com.tradebot0.nativeapp.arena.NO_QTY
import com.tradebot0.nativeapp.arena.OrderSide
import com.tradebot0.nativeapp.arena.OrderTicket
import com.tradebot0.nativeapp.arena.OrderType
import com.tradebot0.nativeapp.arena.Portfolio
import com.tradebot0.nativeapp.arena.PositionSide
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.competitors.Genome
import com.tradebot0.nativeapp.competitors.RULE_GENES
import com.tradebot0.nativeapp.competitors.Seat
import java.math.BigDecimal

/* A session as it is saved between two starts, and how the engine goes on from it. */

private const val SCHEMA = 2
private const val SAVED_POINTS = 1000 // of each equity curve: the last ten days
const val KEPT_FILLS = 200

/** What went wrong with a saved value. */
private class Damaged(message: String) : Exception(message)

// --- Saving ---------------------------------------------------------------------------------

private fun record(o: OrderTicket) = mapOf(
    "portfolio_id" to o.portfolioId, "side" to o.side, "type" to o.type, "qty" to o.qty, "price" to o.price, "stop_loss" to o.stopLoss,
    "take_profit" to o.takeProfit, "reason" to o.reason, "timestamp" to o.timestamp, "order_id" to o.orderId,
)

private fun record(f: FillEvent) = mapOf(
    "order_id" to f.orderId, "portfolio_id" to f.portfolioId, "side" to f.side, "qty" to f.qty, "price" to f.price, "fee" to f.fee, "timestamp" to f.timestamp,
    "realized_pnl" to f.realizedPnl, "reason" to f.reason, "seq" to f.seq, "entry_price" to f.entryPrice, "position_side" to f.positionSide,
)

private fun record(seat: Seat): Map<String, Any?> {
    val p = seat.portfolio
    val g = seat.genome
    return mapOf(
        "portfolio_id" to seat.portfolioId, "initial_cash" to p.initialCash, "cash" to p.cash, "position_qty" to p.positionQty, "position_side" to p.positionSide,
        "avg_entry_price" to p.avgEntryPrice, "open_entry_fee" to p.openEntryFee, "margin_locked" to p.marginLocked, "market_price" to p.marketPrice,
        "realized_pnl" to p.realizedPnl, "total_fees_paid" to p.totalFeesPaid, "gross_profit" to p.grossProfit, "gross_loss" to p.grossLoss,
        "peak_equity" to p.peakEquity, "max_drawdown_pct" to p.maxDrawdownPct, "win_count" to p.winCount, "loss_count" to p.lossCount,
        "breakeven_count" to p.breakevenCount, "total_fills" to p.totalFills, "tripped" to p.isTripped,
        "equity_history" to p.equityHistory.takeLast(SAVED_POINTS).map { listOf(it.ts, it.equity) },
        "genome" to mapOf("generation" to g.generation, "leverage" to g.leverage, "genes" to g.genes),
        "trail" to mapOf("distance" to seat.trailDistance, "best_price" to seat.bestPrice),
    )
}

/** Everything needed to go on later. The caller holds the engine's lock. */
internal fun snapshotOf(engine: LiveEngine): Map<String, Any?> = mapOf(
    "schema_version" to SCHEMA,
    "saved_at" to now(),
    "seats" to engine.seats.map(::record),
    "stops" to engine.broker.stops.values.map(::record),
    "targets" to engine.broker.targets.values.map(::record),
    "pending" to engine.broker.pending.values.map(::record),
    "position_entry_ts" to engine.positionEntryTs.toMap(),
    "fills" to engine.fillRecords.takeLast(KEPT_FILLS).map(::record),
    "evolutions" to engine.evolutions.map { mapOf("ts" to it.ts, "to_gen" to it.toGen, "summary" to it.summary) },
    "auto_evolve_enabled" to engine.autoEvolve,
    "auto_evolve_interval_sec" to engine.evolveEverySec,
    "evolve_clock_sec" to engine.evolveClock,
    "closed_since_evolve" to engine.closedSinceEvolve,
)

// --- Reading one value --------------------------------------------------------------------------

private fun Any?.money(name: String, negative: Boolean = false): BigDecimal {
    val raw = at(name)
    val value = when (raw) { is String -> raw.toBigDecimalOrNull(); is Double -> BigDecimal(raw.toString()); else -> null } ?: throw Damaged("$name is not a number: $raw")
    return if (value.signum() < 0 && !negative) throw Damaged("$name is impossible: $raw") else value
}

private fun Any?.level(name: String): BigDecimal? = if (at(name) == null) null else money(name).takeIf { it.signum() > 0 }
private fun Any?.moment(name: Any): Double = at(name).number()?.takeIf { it >= 0.0 } ?: throw Damaged("$name is not a time")
private fun Any?.count(name: String): Int = maxOf(0, at(name).number()?.toInt() ?: 0)
private fun Any?.word(name: String): String = at(name) as? String ?: throw Damaged("$name is missing")
private inline fun <reified T : Enum<T>> Any?.one(name: String): T = enumValues<T>().firstOrNull { it.name == at(name) } ?: throw Damaged("$name is unknown: ${at(name)}")

private fun order(d: Any?) = OrderTicket(
    portfolioId = d.word("portfolio_id"), side = d.one<OrderSide>("side"), type = d.one<OrderType>("type"), qty = d.money("qty"), price = d.level("price"),
    stopLoss = d.level("stop_loss"), takeProfit = d.level("take_profit"), reason = d.one<ExecutionReason>("reason"), timestamp = d.moment("timestamp"), orderId = d.word("order_id"),
)

private fun fill(d: Any?) = FillEvent(
    orderId = d.word("order_id"), portfolioId = d.word("portfolio_id"), side = d.one<OrderSide>("side"), qty = d.money("qty"), price = d.money("price"), fee = d.money("fee"),
    timestamp = d.moment("timestamp"), realizedPnl = d.money("realized_pnl", negative = true), reason = d.one<ExecutionReason>("reason"),
    seq = d.at("seq").number()?.toLong() ?: throw Damaged("seq is missing"), entryPrice = d.level("entry_price"), positionSide = d.one<PositionSide>("position_side"),
)

/** Every readable entry of a list. A damaged one is left out. */
private fun <T> read(raw: Any?, make: (Any?) -> T): List<T> = raw.list().mapNotNull { try { make(it) } catch (_: Damaged) { null } }

// --- Going on -----------------------------------------------------------------------------------

/** Checks what was saved of one account and returns what puts it back. */
private fun account(p: Portfolio, d: Any?): () -> Unit {
    val cash = d.money("cash", negative = true)
    val initial = d.money("initial_cash")
    val qty = d.money("position_qty")
    val side = d.one<PositionSide>("position_side")
    val held = qty.signum() > 0
    val (entry, fee, margin) = listOf("avg_entry_price", "open_entry_fee", "margin_locked").map { d.money(it) }
    val (price, fees, won, lost, drop) = listOf("market_price", "total_fees_paid", "gross_profit", "gross_loss", "max_drawdown_pct").map { d.money(it) }
    val realized = d.money("realized_pnl", negative = true)
    val peak = d.money("peak_equity", negative = true)
    val curve = read(d.at("equity_history")) { point -> EquityPoint(point.moment(0), mapOf("v" to point.at(1)).money("v", negative = true)) }
    return {
        p.initialCash = initial
        p.cash = cash
        p.positionQty = if (held) qty else NO_QTY
        p.positionSide = if (!held) PositionSide.FLAT else if (side == PositionSide.FLAT) PositionSide.LONG else side
        p.avgEntryPrice = if (held) entry else NO_CASH // a flat account locks nothing
        p.openEntryFee = if (held) fee else NO_CASH
        p.marginLocked = if (held) margin else NO_CASH
        p.marketPrice = price
        p.realizedPnl = realized
        p.totalFeesPaid = fees
        p.grossProfit = won
        p.grossLoss = lost
        p.peakEquity = peak
        p.maxDrawdownPct = drop
        p.winCount = d.count("win_count")
        p.lossCount = d.count("loss_count")
        p.breakevenCount = d.count("breakeven_count")
        p.totalFills = d.count("total_fills")
        p.isTripped = d.at("tripped") == true
        p.equityHistory = ArrayList(curve)
        p.metrics = null
    }
}

/** The settings to go on with. Size and risk belong to the seat; only what evolution or the user changed is taken over. */
private fun genome(seat: Seat, d: Any?): Genome = try {
    val genes = RULE_GENES.mapNotNull { name -> d.at("genes", name).number()?.let { name to it } }.toMap()
    seat.genome.copy(generation = maxOf(1, d.count("generation")), leverage = if (seat.portfolioId == YOU) d.money("leverage") else seat.genome.leverage, genes = genes)
} catch (_: IllegalArgumentException) { seat.genome } catch (_: Damaged) { seat.genome }

/** Puts a saved session back. Everything is read and checked first, so a damaged one changes nothing. */
internal fun restore(engine: LiveEngine, snapshot: Map<*, *>): Boolean {
    val broker = engine.broker
    try {
        val saved = snapshot["seats"].list().associateBy { it.word("portfolio_id") }
        val put = ArrayList<() -> Unit>()
        for (seat in engine.seats) {
            val d = saved[seat.portfolioId] ?: continue
            val account = account(seat.portfolio, d)
            val genome = genome(seat, d.at("genome"))
            val distance = d.at("trail").money("distance")
            val best = d.at("trail").money("best_price")
            put += { account(); seat.genome = genome; seat.portfolio.leverage = genome.leverage; seat.trailDistance = distance; seat.bestPrice = best }
        }
        val holding = saved.filterValues { it.money("position_qty").signum() > 0 }.keys
        fun exits(name: String) = read(snapshot[name], ::order).filter { it.portfolioId in holding && it.price != null }.associateByTo(LinkedHashMap()) { it.portfolioId }
        val entered = (snapshot["position_entry_ts"] as? Map<*, *>).orEmpty().filterKeys { it in holding }.map { (pid, ts) -> pid.toString() to mapOf("ts" to ts).moment("ts") }
        val stops = exits("stops")
        val targets = exits("targets")

        put.forEach { it() }
        broker.stops = stops
        broker.targets = targets
        broker.pending = read(snapshot["pending"], ::order).filter { it.price != null }.associateByTo(LinkedHashMap()) { it.orderId }
        broker.currentPrice = engine.seats.maxOf { it.portfolio.marketPrice }
        engine.positionEntryTs.clear()
        engine.positionEntryTs.putAll(entered)
        engine.fillRecords = read(snapshot["fills"], ::fill)
        engine.evolutions = read(snapshot["evolutions"]) { EvolutionEvent(it.moment("ts"), it.count("to_gen"), it.word("summary")) }.takeLast(SHOWN_EVOLUTIONS)
        engine.autoEvolve = snapshot["auto_evolve_enabled"] != false
        engine.evolveEverySec = maxOf(60, snapshot["auto_evolve_interval_sec"].number()?.toInt() ?: engine.evolveEverySec)
        engine.evolveClock = snapshot["evolve_clock_sec"].number()?.takeIf { it >= 0.0 } ?: 0.0
        engine.closedSinceEvolve = snapshot.count("closed_since_evolve")
        broker.resetSeq(engine.fillRecords.maxOfOrNull { it.seq } ?: 0)
        return true
    } catch (_: Damaged) {
        return false
    }
}
