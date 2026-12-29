package com.tradebot0.nativeapp.arena

import java.math.BigDecimal
import java.util.UUID

/* Orders and the trades they become. */

enum class OrderSide(val way: Int) {
    BUY(1), SELL(-1);

    companion object {
        fun of(way: Int) = if (way > 0) BUY else SELL
    }
}

enum class PositionSide { FLAT, LONG, SHORT }

enum class OrderType { MARKET, LIMIT, STOP_MARKET }

enum class ExecutionReason { SIGNAL, SIGNAL_ENTRY, SIGNAL_EXIT, STOP_LOSS, TAKE_PROFIT, TRAILING_STOP, CIRCUIT_BREAKER, LIQUIDATION }

/** What somebody wants to trade. price: the limit or the trigger, null for a market order. */
data class OrderTicket(
    val portfolioId: String,
    val side: OrderSide,
    val type: OrderType,
    val qty: BigDecimal,
    val price: BigDecimal? = null,
    val stopLoss: BigDecimal? = null,
    val takeProfit: BigDecimal? = null,
    val reason: ExecutionReason = ExecutionReason.SIGNAL,
    val timestamp: Double,
    val symbol: String = SYMBOL,
    val orderId: String = UUID.randomUUID().toString().take(8),
)

/** A trade that happened. positionSide is the position it opened or closed. */
data class FillEvent(
    val orderId: String,
    val portfolioId: String,
    val side: OrderSide,
    val qty: BigDecimal,
    val price: BigDecimal,
    val fee: BigDecimal,
    val timestamp: Double,
    val realizedPnl: BigDecimal = NO_CASH,
    val reason: ExecutionReason = ExecutionReason.SIGNAL,
    val seq: Long = 0,
    val entryPrice: BigDecimal? = null,
    val positionSide: PositionSide = PositionSide.LONG,
    val symbol: String = SYMBOL,
) {
    /** A long is closed by selling, a short by buying back. */
    val isClosing: Boolean get() = side == if (positionSide == PositionSide.SHORT) OrderSide.BUY else OrderSide.SELL

    /** The trade in words: OPEN LONG, CLOSE LONG, OPEN SHORT or COVER SHORT. */
    val actionLabel: String
        get() {
            val short = positionSide == PositionSide.SHORT
            return (if (!isClosing) "OPEN" else if (short) "COVER" else "CLOSE") + if (short) " SHORT" else " LONG"
        }
}

const val SYMBOL = "ETH/USD"
const val COIN = "ETH"
