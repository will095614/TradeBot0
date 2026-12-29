package com.tradebot0.nativeapp.ui

import androidx.compose.ui.graphics.Color
import com.tradebot0.nativeapp.arena.ExecutionReason
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.data.FillView
import com.tradebot0.nativeapp.data.SeatView
import com.tradebot0.nativeapp.intelligence.Bias
import com.tradebot0.nativeapp.intelligence.StoryView
import java.util.Locale
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.round

/* Who is who, and how numbers and trades are said. */

class SeatLook(val letter: String, val name: String, val hex: String) { val color = Color(android.graphics.Color.parseColor(hex)) }

val SEATS = mapOf(
    "comp_agg" to SeatLook("A", "Aggressive", "#FF9DBE"),
    "comp_trail" to SeatLook("T", "Trailing Guard", "#C3EC7E"),
    "comp_orb" to SeatLook("O", "ORB Breakout", "#C4B2FF"),
    "comp_cons" to SeatLook("C", "Conservative", "#8CCBFF"),
    "comp_vwap" to SeatLook("M", "Session Mean", "#FFD873"),
    YOU to SeatLook("Y", "You", "#EDF7F9"),
)

fun nameOf(id: String) = tr(SEATS.getValue(id).name)
fun titleOf(id: String) = if (id == YOU) tr("You#seat") else nameOf(id)

/** What stands on its bead. In Chinese that is the first sign of its name. */
fun signOf(id: String) = if (Words.inEnglish) SEATS.getValue(id).letter else nameOf(id).take(1)

/* The user trades by the bots' rules: 0.05% fee, at most 70% of equity in one position, up to 3x leverage. */
const val START = 100000.0
const val FEE = 0.0005
const val CAP = 70

private fun plain(v: Double) = if (v == floor(v)) v.toLong().toString() else v.toString()

/** The settings of a bot in words: what it is, and how much. */
fun geneWords(key: String, v: Double): Pair<String, String>? = when (key) {
    "breakout_candles" -> tr("Breakout range") to tr("{0} candles", plain(v))
    "min_efficiency" -> tr("Needs a trend of") to number(v)
    "stop_atr" -> tr("Stop distance") to plain(v) + " ATR"
    "trail_atr" -> tr("Stop follows") to tr("{0} ATR behind", plain(v))
    "slow_average_hours" -> tr("Slow average") to tr("{0} h", plain(v))
    "range_minutes" -> tr("Opening range") to tr("{0} min", plain(v))
    "target_atr" -> tr("Target") to plain(v) + " ATR"
    "stretch_atr" -> tr("Reacts at") to tr("{0} ATR from the mean", plain(v))
    "target_share" -> tr("Target") to tr("{0}% of the way back", round(v * 100).toInt())
    "move_hours" -> tr("Looks at moves of") to tr("{0} h", plain(v))
    "move_size" -> tr("Reacts to moves of") to tr("{0} times normal", plain(v))
    "position_ratio_pct" -> tr("Largest position") to tr("{0}% of equity", plain(v))
    "leverage" -> tr("Leverage") to if (v > 1) plain(v) + "x" else tr("None")
    else -> null
}

fun houseRules() = listOf(
    tr("Largest position") to tr("{0}% of equity", CAP), tr("Highest leverage") to "3x", tr("Fee per trade") to "0.05%",
    tr("Trading stops at") to tr("15% loss"), tr("Positions at once") to tr("One"), tr("Starting cash") to "$100,000",
)

// --- Numbers ------------------------------------------------------------------------------

private fun sign(v: Double) = if (v < 0) "\u2212" else "+"
fun percent(v: Double) = sign(v) + number(abs(v)) + "%"
fun dollars(v: Double, places: Int = 0) = sign(v) + "$" + number(abs(v), places)

/** Without zeros at the end: 12.7, 0.0312. */
fun short(v: Double, most: Int): String = number(v, most).let { if ('.' in it) it.trimEnd('0').trimEnd('.') else it }
fun coinsOf(v: Double) = short(v, if (v < 1) 4 else 2)
fun eth(v: Double) = coinsOf(v) + " ETH"
fun lever(v: Double) = if (v > 1) tr("{0}x leverage", plain(v)) else tr("no leverage")

fun span(seconds: Int) = "%02d:%02d:%02d".format(Locale.US, seconds / 3600, seconds % 3600 / 60, seconds % 60)

fun ago(ts: Double): String {
    val m = round((System.currentTimeMillis() / 1000.0 - ts) / 60).toInt().coerceAtLeast(0)
    val hours = round(m / 60.0).toInt()
    val days = round(m / 1440.0).toInt()
    return when {
        m < 1 -> tr("just now")
        m < 60 -> tr("{0} min ago", m)
        m < 1440 -> if (hours > 1) tr("{0} hours ago", hours) else tr("1 hour ago")
        else -> if (days > 1) tr("{0} days ago", days) else tr("1 day ago")
    }
}

fun leaning(v: Double): String = (sign(v) + number(abs(v))).let { if (v > 0.1) tr("Bullish {0}", it) else if (v < -0.1) tr("Bearish {0}", it) else tr("Neutral {0}", it) }

// --- The ranking ------------------------------------------------------------------------------

fun ArenaState.seats(): List<SeatView> = bots + you
fun ArenaState.seat(id: String): SeatView = if (id == YOU) you else bots.firstOrNull { it.id == id } ?: bots.first()

/** The seats in the ranking, the richest first. The user is in it after joining. */
fun ArenaState.field(compete: Boolean): List<SeatView> = (if (compete) seats() else bots).sortedByDescending { it.equity }

/** Seats with the same equity share a place. 0: not in the ranking. */
fun nth(id: String, field: List<SeatView>): Int = field.firstOrNull { it.id == id }?.let { mine -> field.count { it.equity > mine.equity + 0.005 } + 1 } ?: 0
fun placeOf(id: String, field: List<SeatView>): String = nth(id, field).let { if (it == 0) "" else tr(listOf("1st", "2nd", "3rd", "4th", "5th", "6th")[it - 1]) }

// --- Trades -------------------------------------------------------------------------------------

/** A trade in words: what was done, the same as a sentence, why, and what came of it. */
class FillWords(val act: String, val told: String, val why: String, val result: String, val tone: Double)

fun fillWords(f: FillView): FillWords {
    val you = f.seat == YOU
    val why = when (f.reason) {
        ExecutionReason.STOP_LOSS -> if (you) "Hit your stop" else "Hit its stop"
        ExecutionReason.TAKE_PROFIT -> if (you) "Hit your target" else "Hit its target"
        ExecutionReason.TRAILING_STOP -> "Trailing stop was reached"
        ExecutionReason.CIRCUIT_BREAKER -> "Stopped after a 15% loss"
        ExecutionReason.LIQUIDATION -> "Ran out of margin"
        else -> if (f.isEntry) (if (you) "Your order" else "Its rule gave a signal") else if (you) "You closed it" else "Its time was up"
    }
    val amount = eth(f.qty)
    val (act, told) = if (f.isEntry) {
        if (f.side > 0) tr("Opened long {0}", amount) to tr("{1} opened long {0}", amount, nameOf(f.seat)) else tr("Opened short {0}", amount) to tr("{1} opened short {0}", amount, nameOf(f.seat))
    } else {
        if (f.side > 0) tr("Closed long {0}", amount) to tr("{1} closed long {0}", amount, nameOf(f.seat)) else tr("Closed short {0}", amount) to tr("{1} closed short {0}", amount, nameOf(f.seat))
    }
    return FillWords(act, told, tr(why), if (f.isEntry) tr("Open#trade") else dollars(f.pnl), if (f.isEntry) 0.0 else f.pnl)
}

// --- News ----------------------------------------------------------------------------------------

val TOPICS = listOf("all" to "All", "crypto" to "Crypto", "macro" to "Economy", "geopolitics" to "World", "tech" to "Tech", "corporate" to "Filings", "prediction" to "Odds", "forum" to "Forums")
fun topicOf(story: StoryView) = tr(TOPICS.firstOrNull { it.first == story.domain }?.second ?: "News")

/** A direction in words: in short, as a title, and what it means for the bots. */
val DIRECTIONS = mapOf(
    Bias.BIDIRECTIONAL to Triple("Both ways", "Balanced", "No strong news either way. The bots may open longs and shorts at their normal size."),
    Bias.LONG_ONLY to Triple("Long only", "Leaning up", "Strong news supports higher prices. The bots open no new shorts until it fades."),
    Bias.SHORT_ONLY to Triple("Short only", "Leaning down", "Strong news weighs on prices. The bots open no new longs until it fades."),
    Bias.HOLD_CASH to Triple("Nothing new", "Stand aside", "Severe news. The bots open nothing new until it fades. Open positions keep their stops."),
)
