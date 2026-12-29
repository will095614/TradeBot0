package com.tradebot0.nativeapp.arena

import com.tradebot0.nativeapp.competitors.Genome
import com.tradebot0.nativeapp.competitors.Seat
import java.math.BigDecimal
import java.math.RoundingMode

const val YOU = "you"

/** Why an order was not taken, in words for the user. */
class OrderRefused(message: String) : Exception(message)

/** An order as the user fills it in. side: 1 long, -1 short. limit, stop, target: prices, null for none. */
data class HandOrder(val side: Int, val qty: Double, val leverage: Int, val limit: Double? = null, val stop: Double? = null, val target: Double? = null)

/**
 * The sixth seat: the user trades by hand, on the same simulated exchange as the bots.
 *
 * Same fee, slippage, position cap and 15% loss limit as the bots. One position at a time, opened by a market or limit
 * order, with an optional stop and target.
 */
class ManualSeat(initialCash: BigDecimal) : Seat {
    override val portfolioId = YOU
    override val title = "You"
    override var genome = Genome(positionRatio = POSITION_CAP)
    override val portfolio = Portfolio(YOU, title, initialCash)
    override val maxPositionRatio: BigDecimal get() = POSITION_CAP

    // Stops of the user never move by themselves.
    override var trailDistance: BigDecimal = ZERO
    override var bestPrice: BigDecimal = ZERO

    /** The limit order that has not been filled yet. */
    fun waiting(broker: BrokerSim): OrderTicket? = broker.pending.values.firstOrNull { it.portfolioId == YOU }

    /**
     * Places a market or limit order. Returns the fill, or null while a limit order waits. A new limit order takes the
     * place of the one that is waiting.
     */
    fun open(broker: BrokerSim, order: HandOrder, ts: Double): FillEvent? {
        val p = portfolio
        if (p.direction != 0) throw OrderRefused("Close your position first")
        if (p.isTripped) throw OrderRefused("Your seat stopped after a 15% loss. Reset the portfolios to trade again")
        val side = if (order.side == -1) -1 else 1
        val qty = number(order.qty, "size", 4, RoundingMode.DOWN)
        val leverage = number(order.leverage.toDouble(), "leverage", 0)
        if (leverage > MAX_LEVERAGE) throw OrderRefused("Leverage goes up to ${MAX_LEVERAGE}x")
        var limit = level(order.limit, "limit price")
        val now = broker.currentPrice
        if (limit != null && (limit - now).signum() * side >= 0) limit = null // the price is already there, so take the better one
        val entry = limit ?: now
        val (stop, target) = levels(order.stop, order.target, side, entry, "your entry")
        if (qty * entry > p.totalEquity * POSITION_CAP * RiskGuard.CAP_ROOM) throw OrderRefused("One position can hold 70% of your equity at most")

        cancel(broker)
        genome = genome.copy(leverage = leverage)
        p.leverage = leverage
        val fill = broker.submit(OrderTicket(
            portfolioId = YOU, side = OrderSide.of(side), type = if (limit == null) OrderType.MARKET else OrderType.LIMIT, qty = qty, price = limit,
            stopLoss = stop, takeProfit = target, reason = ExecutionReason.SIGNAL_ENTRY, timestamp = ts,
        ))
        if (fill == null && waiting(broker) == null) {
            throw OrderRefused(if ("margin" in broker.rejections.last().second) "Not enough cash for this size" else "The order was not accepted. Change it and try again")
        }
        return fill
    }

    /** Takes back the waiting limit order. False when there is none. */
    fun cancel(broker: BrokerSim): Boolean = waiting(broker)?.let { broker.pending.remove(it.orderId) } != null

    /** Sets, moves or removes the stop and target of the open position. */
    fun moveLevels(broker: BrokerSim, stop: Double?, target: Double?, ts: Double) {
        val (near, far) = levels(stop, target, holding(), broker.currentPrice, "the price now")
        broker.setExit(YOU, near, ts, ExecutionReason.STOP_LOSS)
        broker.setExit(YOU, far, ts, ExecutionReason.TAKE_PROFIT)
    }

    /** Closes a share of the position at market. */
    fun close(broker: BrokerSim, percent: Int, ts: Double): FillEvent {
        val way = holding()
        val held = portfolio.positionQty
        val share = minOf(HUNDRED, number(percent.toDouble(), "share", 0)).divide(HUNDRED, EXACT)
        return broker.submit(OrderTicket(
            portfolioId = YOU, side = OrderSide.of(-way), type = OrderType.MARKET, qty = if (share >= ONE) held else coins(held * share),
            reason = ExecutionReason.SIGNAL_EXIT, timestamp = ts,
        )) ?: throw OrderRefused("The position could not be closed. Try again")
    }

    /** 1 while the user is long, -1 while short. */
    private fun holding(): Int = portfolio.direction.takeIf { it != 0 } ?: throw OrderRefused("There is no open position")

    companion object {
        val MAX_LEVERAGE = BigDecimal("3")
        val POSITION_CAP = BigDecimal("0.70")

        /** A positive number from the screen, rounded to the step the exchange uses. */
        private fun number(value: Double, name: String, places: Int, rounding: RoundingMode = RoundingMode.HALF_UP): BigDecimal {
            val rounded = if (value.isNaN() || value.isInfinite()) ZERO else BigDecimal(value.toString()).setScale(places, rounding)
            return if (rounded.signum() > 0) rounded else throw OrderRefused("Enter a $name above zero")
        }

        /** An optional price: null or zero mean there is none. */
        private fun level(value: Double?, name: String): BigDecimal? = if (value == null || value == 0.0) null else number(value, name, 2)

        /** Checks that the stop limits a loss and the target takes a gain. */
        private fun levels(stop: Double?, target: Double?, side: Int, price: BigDecimal, name: String): Pair<BigDecimal?, BigDecimal?> {
            val near = level(stop, "stop price")
            val far = level(target, "target price")
            if (near != null && (near - price).signum() * side >= 0) throw OrderRefused("The stop has to be ${if (side > 0) "below" else "above"} $name")
            if (far != null && (far - price).signum() * side <= 0) throw OrderRefused("The target has to be ${if (side > 0) "above" else "below"} $name")
            return near to far
        }
    }
}
