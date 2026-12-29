package com.tradebot0.nativeapp.arena

import java.math.BigDecimal
import java.math.MathContext
import java.math.RoundingMode
import kotlin.math.floor

/* One account: cash, the open position and its results, all in exact decimals. */

/** Divisions keep 28 digits, like the desktop app. */
val EXACT = MathContext(28, RoundingMode.HALF_EVEN)
val ZERO: BigDecimal = BigDecimal.ZERO
val ONE: BigDecimal = BigDecimal.ONE
val HUNDRED = BigDecimal("100")
val NO_CASH = BigDecimal("0.00")
val NO_QTY = BigDecimal("0.0000")
val CENT = BigDecimal("0.01")
private const val FINE_POINTS = 120 // the equity curve has a point for every minute this far back, before that one for every 15
private const val KEPT_POINTS = 10000 // more than 95 days of the latter
const val SLOT_SEC = 900.0

/** Rounded to the cent. */
fun cents(value: BigDecimal): BigDecimal = value.setScale(2, RoundingMode.HALF_UP)

/** Rounded to the smallest amount the exchange trades. */
fun coins(value: BigDecimal): BigDecimal = value.setScale(4, RoundingMode.HALF_UP)

/** True for a price or an amount one can calculate with: there and above zero. */
fun usable(value: BigDecimal?): Boolean = value != null && value.signum() > 0

class EquityPoint(val ts: Double, val equity: BigDecimal)

/** The books of one seat. Every trade goes through applyFill, every price through updateMarketPrice. */
class Portfolio(
    val id: String,
    val name: String,
    initialCash: BigDecimal = BigDecimal("100000.00"),
    var leverage: BigDecimal = ONE,
    val feeRate: BigDecimal = BigDecimal("0.0005"),
) {
    var initialCash: BigDecimal = cents(initialCash)
    var cash: BigDecimal = NO_CASH
    var positionQty: BigDecimal = NO_QTY
    var positionSide = PositionSide.FLAT
    var avgEntryPrice: BigDecimal = NO_CASH
    var openEntryFee: BigDecimal = NO_CASH
    var marginLocked: BigDecimal = NO_CASH
    var realizedPnl: BigDecimal = NO_CASH
    var totalFeesPaid: BigDecimal = NO_CASH
    var grossProfit: BigDecimal = NO_CASH
    var grossLoss: BigDecimal = NO_CASH

    // A trade that ends exactly even counts as closed, but neither as won nor as lost.
    var winCount = 0
    var lossCount = 0
    var breakevenCount = 0
    var totalFills = 0
    var marketPrice: BigDecimal = NO_CASH
    var peakEquity: BigDecimal = NO_CASH
    var maxDrawdownPct: BigDecimal = NO_CASH
    var isTripped = false
    var equityHistory = ArrayList<EquityPoint>()
    internal var metrics: Metrics? = null // of the leaderboard; null: calculate them anew

    init {
        reset()
    }

    /** Back to the start: no position, no history, the initial cash. */
    fun reset() {
        cash = initialCash
        goFlat()
        realizedPnl = NO_CASH
        totalFeesPaid = NO_CASH
        grossProfit = NO_CASH
        grossLoss = NO_CASH
        winCount = 0
        lossCount = 0
        breakevenCount = 0
        totalFills = 0
        marketPrice = NO_CASH
        peakEquity = cash
        maxDrawdownPct = NO_CASH
        isTripped = false
        equityHistory = ArrayList()
        metrics = null
    }

    private fun goFlat() {
        positionQty = NO_QTY
        positionSide = PositionSide.FLAT
        avgEntryPrice = NO_CASH
        openEntryFee = NO_CASH
        marginLocked = NO_CASH
    }

    // --- What it is worth ----------------------------------------------------------

    /** 1 for a long position, -1 for a short one, 0 for none. */
    val direction: Int get() = if (positionQty.signum() <= 0) 0 else if (positionSide == PositionSide.SHORT) -1 else 1

    /** What the cost of a new position is divided by. */
    val effectiveLeverage: BigDecimal get() = if (usable(leverage)) leverage else ONE

    /** Result of this much of the position at a price, before fees. */
    private fun gain(price: BigDecimal, qty: BigDecimal): BigDecimal {
        val moved = (price - avgEntryPrice) * qty
        return cents(if (positionSide == PositionSide.SHORT) moved.negate() else moved)
    }

    /** Cash, margin and the result of the open position if the price was this. */
    fun equityAt(price: BigDecimal): BigDecimal = cash + marginLocked + gain(price, positionQty)

    val unrealizedPnl: BigDecimal
        get() = if (direction == 0 || marketPrice.signum() <= 0) NO_CASH else gain(marketPrice, positionQty)

    val totalEquity: BigDecimal get() = if (direction != 0) cents(cash + marginLocked + unrealizedPnl) else cash

    val roiPct: BigDecimal
        get() = if (initialCash.signum() <= 0) NO_CASH else cents((totalEquity - initialCash).divide(initialCash, EXACT) * HUNDRED)

    val closedTrades: Int get() = winCount + lossCount + breakevenCount

    // --- Prices ------------------------------------------------------------------------

    private fun noteDrawdown(equity: BigDecimal) {
        if (equity < peakEquity && peakEquity.signum() > 0) {
            val drop = (peakEquity - equity).divide(peakEquity, EXACT) * HUNDRED
            if (drop > maxDrawdownPct) maxDrawdownPct = cents(drop)
        }
    }

    /** Values the account at a new price. low and high: how far the price went since the last one. */
    fun updateMarketPrice(price: BigDecimal, ts: Double, low: BigDecimal? = null, high: BigDecimal? = null) {
        if (!usable(price)) return
        val px = cents(price)
        marketPrice = px
        if (direction != 0) {
            val best = if (direction > 0) high else low
            val worst = if (direction > 0) low else high
            if (best != null && usable(best) && best.compareTo(px) != 0) peakEquity = maxOf(peakEquity, equityAt(best))
            if (worst != null && usable(worst) && worst.compareTo(px) != 0) noteDrawdown(equityAt(worst))
        }
        val equity = if (direction != 0) equityAt(px) else cash
        peakEquity = maxOf(peakEquity, equity)
        noteDrawdown(equity)
        addPoint(ts, equity)
    }

    /** The curve covers the whole session, finer for the last two hours. */
    private fun addPoint(ts: Double, equity: BigDecimal) {
        val curve = equityHistory
        if (curve.isNotEmpty() && floor(curve.last().ts / 60) == floor(ts / 60)) {
            curve[curve.size - 1] = EquityPoint(ts, equity)
            return
        }
        curve.add(EquityPoint(ts, equity))
        val old = curve.size - FINE_POINTS
        if (old > 0 && floor(curve[old - 1].ts / SLOT_SEC) == floor(curve[old].ts / SLOT_SEC)) curve.removeAt(old - 1)
        if (curve.size > KEPT_POINTS) curve.subList(0, curve.size - KEPT_POINTS).clear()
    }

    // --- Trades --------------------------------------------------------------------------

    /**
     * Books a trade and returns it with its result.
     *
     * It opens or enlarges a position, or closes all or part of one. Throws, and changes nothing, when the numbers
     * are impossible, the cash is not enough or more would be closed than is there.
     */
    fun applyFill(fill: FillEvent): FillEvent {
        require(usable(fill.qty) && usable(fill.price)) { "Invalid fill in $id: ${fill.qty} at ${fill.price}" }
        require(fill.fee.signum() >= 0) { "Invalid fill fee in $id: ${fill.fee}" }
        val booked = fill.copy(qty = coins(fill.qty), price = cents(fill.price), fee = cents(fill.fee))
        require(usable(booked.qty) && usable(booked.price)) { "Fill rounds to nothing in $id: ${fill.qty} at ${fill.price}" }
        val way = fill.side.way
        val done = if (direction == -way) close(booked) else open(booked, way)
        totalFeesPaid = cents(totalFeesPaid + booked.fee)
        totalFills += 1
        updateMarketPrice(booked.price, fill.timestamp)
        return done
    }

    /** Opens a position, or adds to the one that goes the same way. */
    private fun open(fill: FillEvent, way: Int): FillEvent {
        val margin = cents(cents(fill.qty * fill.price).divide(effectiveLeverage, EXACT))
        val cost = margin + fill.fee
        require(cost <= cash) { "Insufficient cash in $id: need $cost, have $cash" }
        if (direction != 0) {
            val total = coins(positionQty + fill.qty)
            avgEntryPrice = (positionQty * avgEntryPrice + fill.qty * fill.price).divide(total, EXACT).setScale(6, RoundingMode.HALF_UP)
            positionQty = total
        } else {
            goFlat()
            avgEntryPrice = fill.price
            positionQty = fill.qty
            positionSide = if (way > 0) PositionSide.LONG else PositionSide.SHORT
        }
        openEntryFee += fill.fee
        marginLocked += margin
        cash = cents(cash - cost)
        return fill.copy(positionSide = positionSide)
    }

    /** Closes all or part of the position. Its margin and its entry fee go in proportion. */
    private fun close(fill: FillEvent): FillEvent {
        require(fill.qty <= positionQty) { "Closing too much in $id: ${fill.qty}, holding $positionQty" }
        val entry = avgEntryPrice
        val side = positionSide
        val left = coins(positionQty - fill.qty)
        val share = if (left.signum() > 0) fill.qty.divide(positionQty, EXACT) else ONE
        val entryFee = cents(openEntryFee * share)
        val margin = minOf(marginLocked, cents(marginLocked * share))
        val gained = gain(fill.price, fill.qty)
        val pnl = cents(gained - fill.fee - entryFee)

        realizedPnl += pnl
        when (pnl.signum()) {
            1 -> { winCount += 1; grossProfit += pnl }
            -1 -> { lossCount += 1; grossLoss -= pnl }
            else -> breakevenCount += 1
        }
        cash = cents(cash + margin + gained - fill.fee)
        if (left.signum() > 0) {
            positionQty = left
            marginLocked = cents(marginLocked - margin)
            openEntryFee = maxOf(NO_CASH, openEntryFee - entryFee)
        } else goFlat()
        return fill.copy(realizedPnl = pnl, entryPrice = entry, positionSide = side)
    }
}
