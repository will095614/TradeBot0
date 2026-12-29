package com.tradebot0.nativeapp.arena

import java.math.BigDecimal

/**
 * The rules every order has to keep, whoever sends it. Opening is limited by the size of a position, the cash and a
 * loss of 15%. Closing is always allowed: it lowers the risk.
 */
object RiskGuard {
    val MAX_DRAWDOWN_PCT = BigDecimal("15.00")
    val CAP_ROOM = BigDecimal("1.005") // slippage may take a position this far over its largest size

    /** Why the order may not be filled, null when it may. slippage: how much worse than the price it fills, as a share. */
    fun objection(ticket: OrderTicket, p: Portfolio, cap: BigDecimal, marketPrice: BigDecimal, slippage: BigDecimal = ZERO): String? {
        val market = ticket.type == OrderType.MARKET
        if (!usable(ticket.qty) || !usable(coins(ticket.qty))) return "Order quantity must be positive."
        if (!market && ticket.price == null) return "${ticket.type} order requires an explicit price."
        val price = if (market) marketPrice else ticket.price!!
        if (!usable(marketPrice) || !usable(price) || !usable(cents(price))) return "The price must be positive and finite."
        if (slippage.signum() < 0) return "Slippage must be finite and non-negative."
        if (!usable(cap)) return "Max position ratio must be positive and finite."
        if (ticket.stopLoss != null && !usable(ticket.stopLoss)) return "Stop-loss price must be positive and finite."
        if (ticket.takeProfit != null && !usable(ticket.takeProfit)) return "Take-profit price must be positive and finite."

        val qty = coins(ticket.qty)
        val way = ticket.side.way
        if (p.direction == -way) {
            return if (qty > p.positionQty) "Closing $qty, holding ${p.positionQty}" else null
        }
        if (p.isTripped) return "Portfolio ${p.id} circuit breaker is tripped."
        if (p.maxDrawdownPct >= MAX_DRAWDOWN_PCT) return "Max drawdown exceeded (${p.maxDrawdownPct}% >= $MAX_DRAWDOWN_PCT%)."

        val entry = if (ticket.type == OrderType.LIMIT) cents(price) else maxOf(CENT, cents(price * (ONE + slippage * BigDecimal(way))))
        val name = if (way > 0) "Long" else "Short"
        if (ticket.stopLoss != null && (ticket.stopLoss - entry).signum() * way >= 0) return "$name stop-loss is on the wrong side of the entry price."
        if (ticket.takeProfit != null && (ticket.takeProfit - entry).signum() * way <= 0) return "$name take-profit is on the wrong side of the entry price."

        // The largest position is a share of the equity. Leverage lowers the margin, never this limit.
        val value = cents(qty * entry)
        if (cents(p.positionQty * marketPrice) + value > cents(p.totalEquity * cap * CAP_ROOM)) return "Order exceeds max position cap ($cap of equity)"
        val needed = cents(value.divide(p.effectiveLeverage, EXACT)) + cents(qty * entry * p.feeRate)
        return if (needed > p.cash) "Insufficient margin: requires $needed, available cash ${p.cash}" else null
    }
}
