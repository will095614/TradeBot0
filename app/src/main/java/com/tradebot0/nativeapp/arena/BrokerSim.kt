package com.tradebot0.nativeapp.arena

import java.math.BigDecimal

/** What the price did since the last tick. open is null when it is not known. */
private class Bar(val price: BigDecimal, val high: BigDecimal, val low: BigDecimal, val open: BigDecimal?, val ts: Double) {
    /** Whether the price was at the level or beyond it. way: 1 for above, -1 for below. */
    fun touches(level: BigDecimal, way: Int) = if (way > 0) high >= level else low <= level

    /**
     * What an order that waited at the level gets: the level, or the start of the bar where the price jumped over it.
     * way: 1 when the price came from below. Never a price that was not traded.
     */
    fun fill(level: BigDecimal, way: Int, start: BigDecimal?): BigDecimal {
        val at = if (start == null) level else if (way > 0) maxOf(start, level) else minOf(start, level)
        return maxOf(CENT, low, minOf(high, at))
    }
}

/**
 * The simulated exchange. All seats trade here, at the same prices and by the same rules.
 *
 * Market orders fill at once, with slippage. Limit and stop orders wait in [pending] until the price reaches them.
 * Whatever RiskGuard or the account refuses ends up in [rejections].
 */
class BrokerSim(private val slippagePct: BigDecimal = BigDecimal("0.0002"), private val poolDepth: BigDecimal = POOL_DEPTH, private val keptFills: Int = Int.MAX_VALUE) {
    val portfolios = LinkedHashMap<String, Portfolio>()
    private val caps = HashMap<String, BigDecimal>() // largest position, as a share of the equity
    var stops = LinkedHashMap<String, OrderTicket>() // by seat
    var targets = LinkedHashMap<String, OrderTicket>() // by seat
    var pending = LinkedHashMap<String, OrderTicket>() // by order
    var currentPrice: BigDecimal = NO_CASH
    var currentAtr = BigDecimal("12.00")
    val fills = ArrayList<FillEvent>()
    val rejections = ArrayList<Pair<String, String>>()
    var lastSeq = 0L
        private set

    /**
     * Goes on numbering trades above this. Never below what was reached: the numbers are the keys of the trade history,
     * so a repeated one would overwrite an earlier trade.
     */
    fun resetSeq(start: Long) { lastSeq = maxOf(lastSeq, start) }

    fun register(portfolio: Portfolio, maxPositionRatio: BigDecimal) {
        portfolios[portfolio.id] = portfolio
        caps[portfolio.id] = maxPositionRatio
    }

    // --- Prices ------------------------------------------------------------------------

    val hasSlippage: Boolean get() = slippagePct.signum() > 0

    /** The price an order really gets: half the spread, more for a large order and in a wild market. A limit order gets its own price. */
    fun priceWithSlippage(side: OrderSide, type: OrderType, qty: BigDecimal, mid: BigDecimal, atr: BigDecimal): BigDecimal {
        if (type == OrderType.LIMIT) return mid
        val spread = if (slippagePct.signum() > 0) slippagePct else BigDecimal("0.0001")
        val depth = if (poolDepth.signum() > 0) poolDepth else POOL_DEPTH
        val part = minOf(BigDecimal("1.5"), qty.divide(depth, EXACT))
        val size = BigDecimal("0.0005").multiply(part.multiply(part, EXACT), EXACT)
        val swing = if (usable(atr) && mid.signum() > 0) atr.divide(mid, EXACT).multiply(BigDecimal("0.015"), EXACT) else ZERO
        val worse = mid.multiply(spread, EXACT) + mid.multiply(size + swing, EXACT)
        return maxOf(CENT, cents(if (side == OrderSide.BUY) mid + worse else mid - worse))
    }

    // --- Orders -------------------------------------------------------------------------

    /** Fills an order and returns the trade. null when it waits for its price, or was refused. */
    fun submit(ticket: OrderTicket): FillEvent? {
        val portfolio = account(ticket)
        if (ticket.type == OrderType.MARKET || ticket.price == null) return execute(ticket)
        // An order that could not be filled at its own price is refused now, not when that price comes.
        val no = RiskGuard.objection(ticket, portfolio, cap(ticket), ticket.price)
            ?: if (ticket.orderId in pending) "Duplicate pending order: ${ticket.orderId}" else null
        if (no != null) return refuse(ticket, no)
        val now = currentPrice
        if (now.signum() > 0 && reached(ticket, Bar(now, now, now, null, ticket.timestamp))) return execute(ticket)
        pending[ticket.orderId] = ticket
        return null
    }

    /** Puts the stop of the open position at a price, or its target (reason: TAKE_PROFIT). null takes it away. */
    fun setExit(pid: String, level: BigDecimal?, ts: Double, reason: ExecutionReason = ExecutionReason.STOP_LOSS) {
        val target = reason == ExecutionReason.TAKE_PROFIT
        val orders = if (target) targets else stops
        if (level == null) { orders.remove(pid); return }
        val p = portfolios.getValue(pid)
        orders[pid] = OrderTicket(
            portfolioId = pid, side = OrderSide.of(-p.direction), type = if (target) OrderType.LIMIT else OrderType.STOP_MARKET,
            qty = p.positionQty, price = maxOf(CENT, cents(level)), reason = reason, timestamp = ts,
        )
    }

    private fun account(ticket: OrderTicket) = portfolios[ticket.portfolioId] ?: error("Unknown portfolio ${ticket.portfolioId}")

    private fun cap(ticket: OrderTicket) = caps[ticket.portfolioId] ?: BigDecimal("0.50")

    private fun refuse(ticket: OrderTicket, reason: String): FillEvent? {
        rejections.add(ticket.portfolioId to reason)
        if (rejections.size > KEPT_REJECTIONS) rejections.subList(0, rejections.size - KEPT_REJECTIONS).clear()
        return null
    }

    /** A limit order waits for a better price, a stop order for a worse one. */
    private fun reached(ticket: OrderTicket, bar: Bar): Boolean {
        val buys = ticket.side == OrderSide.BUY
        val stop = ticket.type == OrderType.STOP_MARKET
        return bar.touches(ticket.price!!, if (buys == stop) 1 else -1)
    }

    /** Fills an order whose time has come. ticket.price is where it is filled, null: at the price now. */
    private fun execute(ticket: OrderTicket): FillEvent? {
        val portfolio = account(ticket)
        val price = ticket.price ?: currentPrice
        val qty = if (usable(ticket.qty)) coins(ticket.qty) else ZERO
        var fillPrice = price
        var slippage = ZERO
        if (qty.signum() > 0 && usable(price)) {
            if (ticket.type != OrderType.LIMIT && slippagePct.signum() > 0) {
                fillPrice = priceWithSlippage(ticket.side, ticket.type, qty, price, currentAtr)
                slippage = (fillPrice - price).abs().divide(price, EXACT)
            }
            fillPrice = cents(fillPrice)
        }
        // The account and the guard look at the same price, slippage included.
        RiskGuard.objection(ticket, portfolio, cap(ticket), price, slippage)?.let { return refuse(ticket, it) }
        val fill = try {
            portfolio.applyFill(FillEvent(
                orderId = ticket.orderId, portfolioId = ticket.portfolioId, side = ticket.side, qty = qty, price = fillPrice,
                fee = cents(qty * fillPrice * portfolio.feeRate), timestamp = ticket.timestamp, reason = ticket.reason, seq = lastSeq + 1, symbol = ticket.symbol,
            ))
        } catch (e: IllegalArgumentException) { // one account that cannot book a trade must not stop the others
            return refuse(ticket, "Not booked: ${e.message}")
        }
        lastSeq += 1
        fills.add(fill)
        if (fills.size > keptFills) fills.subList(0, fills.size - keptFills).clear()
        renewExits(ticket, portfolio, opened = !fill.isClosing)
        return fill
    }

    /** Stop and target follow the size of the position, and end with it. */
    private fun renewExits(ticket: OrderTicket, portfolio: Portfolio, opened: Boolean) {
        val pid = ticket.portfolioId
        if (portfolio.direction == 0) {
            stops.remove(pid)
            targets.remove(pid)
            dropOrders(pid, EXIT_REASONS) // they would open a new position instead of closing one
            return
        }
        val fresh = opened && portfolio.positionQty.compareTo(coins(ticket.qty)) == 0
        for ((orders, level, reason) in listOf(Triple(stops, ticket.stopLoss, ExecutionReason.STOP_LOSS), Triple(targets, ticket.takeProfit, ExecutionReason.TAKE_PROFIT))) {
            if (opened && usable(level)) setExit(pid, level, ticket.timestamp, reason)
            else if (fresh) orders.remove(pid) // of an earlier position
            else orders[pid]?.let { orders[pid] = it.copy(qty = portfolio.positionQty) }
        }
    }

    private fun dropOrders(pid: String, reasons: Set<ExecutionReason>? = null) {
        pending.values.removeAll { it.portfolioId == pid && (reasons == null || it.reason in reasons) }
    }

    // --- One tick ---------------------------------------------------------------------------

    /**
     * Moves the market and returns the trades that follow from it.
     *
     * First every position is checked for an exit, losses before gains when a bar touched both. Then the accounts are
     * valued and stopped after a 15% loss. Only then may waiting orders open something new: a crash must not buy into itself.
     */
    fun onTick(price: BigDecimal, ts: Double, high: BigDecimal? = null, low: BigDecimal? = null, open: BigDecimal? = null): List<FillEvent> {
        if (!usable(price)) return emptyList()
        val bar = Bar(
            price, if (high != null && usable(high)) maxOf(price, high) else price, if (low != null && usable(low)) minOf(price, low) else price,
            open?.takeIf(::usable), ts,
        )
        currentPrice = price
        val done = ArrayList<FillEvent>()
        for ((pid, p) in portfolios) if (p.direction != 0) done += exits(pid, p, bar)
        for ((pid, p) in portfolios) {
            p.updateMarketPrice(price, bar.ts, low = bar.low, high = bar.high)
            done += stopAfterLoss(pid, p, bar)
        }
        val opened = pending.values.toList().flatMap { tryPending(it, bar) }
        done += opened
        val now = Bar(price, price, price, null, ts)
        for (pid in opened.map { it.portfolioId }.distinct()) {
            val p = portfolios.getValue(pid)
            p.updateMarketPrice(price, bar.ts)
            done += liquidate(pid, p, now).ifEmpty { stopAfterLoss(pid, p, now) }
        }
        return done
    }

    /** Liquidation, stop, waiting orders that close, and target, in the order the price reaches them. */
    private fun exits(pid: String, p: Portfolio, bar: Bar): List<FillEvent> {
        val way = p.direction
        val stop = stops[pid]
        val target = targets[pid]
        val limit = liquidationPrice(p, bar)
        val stopped = stop != null && bar.touches(stop.price!!, -way)
        if (limit != null && (!stopped || (stop!!.price!! - limit).signum() * way <= 0 || bar.open != null && (bar.open - limit).signum() * way <= 0)) {
            return liquidate(pid, p, bar)
        }
        if (stopped) {
            val at = stop!!.price!!
            val kept = (at - p.avgEntryPrice).signum() * way > 0 // a stop on the right side of the entry kept a gain
            return leave(pid, p, bar.fill(at, -way, bar.open), if (kept) ExecutionReason.TRAILING_STOP else stop.reason, bar.ts)
        }
        val done = ArrayList<FillEvent>()
        for (order in pending.values.toList()) if (order.portfolioId == pid && p.direction == -order.side.way) done += tryPending(order, bar)
        if (p.direction != 0 && target != null && bar.touches(target.price!!, way)) {
            done += leave(pid, p, bar.fill(target.price, way, bar.open), ExecutionReason.TAKE_PROFIT, bar.ts)
        }
        return done
    }

    /** Closes the whole position at a price, less slippage. */
    private fun leave(pid: String, p: Portfolio, price: BigDecimal, reason: ExecutionReason, ts: Double): List<FillEvent> =
        listOfNotNull(execute(OrderTicket(portfolioId = pid, side = OrderSide.of(-p.direction), type = OrderType.MARKET, qty = p.positionQty, price = price, reason = reason, timestamp = ts)))

    /** Fills a waiting order once its price has come. A stop order gets what the market gives then. */
    private fun tryPending(order: OrderTicket, bar: Bar): List<FillEvent> {
        if (order.orderId !in pending || !reached(order, bar)) return emptyList()
        pending.remove(order.orderId)
        var price = order.price!!
        if (order.type == OrderType.STOP_MARKET) price = bar.fill(price, order.side.way, bar.open)
        return listOfNotNull(execute(order.copy(price = price, timestamp = bar.ts)))
    }

    // --- Limits of an account ----------------------------------------------------------------

    /** Where the margin was used up, or null when it was not. A long that is paid in full has no such price. */
    private fun liquidationPrice(p: Portfolio, bar: Bar): BigDecimal? {
        val way = p.direction
        if (way == 0 || p.marginLocked.signum() <= 0) return null
        if (way > 0 && p.marginLocked >= cents(p.avgEntryPrice * p.positionQty) - BigDecimal("0.05")) return null
        val worst = if (way > 0) bar.low else bar.high
        val left = minOf(p.equityAt(bar.price), p.equityAt(worst)) - p.cash
        if (left > p.marginLocked * MAINTENANCE) return null
        val room = (p.marginLocked * (ONE - MAINTENANCE)).divide(p.positionQty, EXACT)
        return maxOf(CENT, cents(if (way > 0) p.avgEntryPrice - room else p.avgEntryPrice + room))
    }

    /** Closes a position that has used up its margin, and stops the seat. */
    private fun liquidate(pid: String, p: Portfolio, bar: Bar): List<FillEvent> {
        val limit = liquidationPrice(p, bar) ?: return emptyList()
        p.isTripped = true
        dropOrders(pid)
        return leave(pid, p, bar.fill(limit, -p.direction, bar.open ?: bar.price), ExecutionReason.LIQUIDATION, bar.ts)
    }

    /** After a loss of 15% the seat closes what it has and trades no more. */
    private fun stopAfterLoss(pid: String, p: Portfolio, bar: Bar): List<FillEvent> {
        if (p.isTripped || p.maxDrawdownPct < RiskGuard.MAX_DRAWDOWN_PCT) return emptyList()
        p.isTripped = true
        dropOrders(pid)
        return if (p.direction != 0) leave(pid, p, bar.price, ExecutionReason.CIRCUIT_BREAKER, bar.ts) else emptyList()
    }

    private companion object {
        /** How deep the order book is taken to be, in ETH: an assumption of the slippage model, not a measurement. */
        val POOL_DEPTH = BigDecimal("200.0")
        /** A position is liquidated once only this share of its margin is left. */
        val MAINTENANCE = BigDecimal("0.10")
        const val KEPT_REJECTIONS = 500
        val EXIT_REASONS = setOf(ExecutionReason.STOP_LOSS, ExecutionReason.TAKE_PROFIT, ExecutionReason.TRAILING_STOP, ExecutionReason.SIGNAL_EXIT)
    }
}
