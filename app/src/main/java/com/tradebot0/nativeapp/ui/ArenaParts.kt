package com.tradebot0.nativeapp.ui

import android.os.Build
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.toggleableState
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.data.SeatView
import kotlinx.coroutines.delay
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * How much room there is. It follows the window, which changes when the phone is turned or unfolded, or shares its screen.
 * wide: panels stand beside the chart. low: a phone on its side. large: a tablet on its side. tight: a small phone, where
 * everything is a little smaller. squat: half of a divided screen, which has room for the most important things only.
 */
class Fit(val w: Dp, val h: Dp) {
    val wide = w > h * 1.05f && w >= if (h < 560.dp) 600.dp else 720.dp
    val low = wide && h < 560.dp
    val large = wide && !low && w >= 900.dp
    val squat = !wide && h < 540.dp
    val tight = !wide && h < 720.dp

    /** A screen for one hand: the bots as small tiles or lines, and the tools as icons next to the length of the candles. */
    val hand = low || !wide && (w < 600.dp || tight)
}

// --- The top: the price ----------------------------------------------------------------------

@Composable
fun Head(stage: Stage, d: ArenaState, fit: Fit, modifier: Modifier = Modifier) {
    val q = d.quote
    val short = fit.low || fit.squat // everything in two lines
    val seen by animateFloatAsState(if (stage.toast != null && !fit.wide) 0f else 1f, tween(240), label = "head")
    Column(modifier.graphicsLayer { alpha = seen }) {
        Row(Modifier.height(if (short) 20.dp else 24.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
            Say("ETH/USD", Type.bold)
            Dot(if (stage.offline) DOWN else if (d.paused) Color(0xFFFFD873) else UP)
            Say(tr(if (stage.offline) "No connection" else if (d.paused) "Paused, paper trading" else "Live, paper trading"), Type.body, color = MUTED, lines = 1)
        }
        if (short && q.price > 0) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Digits(number(q.price), Type.price.size(34.sp, 38.sp), Modifier.alignByBaseline())
            Digits(percent(q.changePct), Type.bold, Modifier.alignByBaseline(), if (q.changePct >= 0) UP else WARN)
        } else if (q.price > 0) Digits(number(q.price), if (fit.tight) Type.price.size(40.sp, 44.sp) else if (fit.hand) Type.price.size(46.sp, 50.sp) else Type.price)
        else Say(tr("No price yet"), Type.price.size(34.sp, 54.sp))
        if (!short && q.price > 0 && (fit.wide || !stage.ordering)) Row(Modifier.height(22.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) {
            Row { Filled("{0} in 24 hours", Type.bold, if (q.changePct >= 0) UP else WARN, percent(q.changePct)) }
            if (q.high > 0) Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Say(number(q.low, 0), Type.body)
                Track(if (q.high > q.low) (q.price - q.low) / (q.high - q.low) * 100 else 50.0, Modifier.width(if (fit.w < 390.dp) 58.dp else 84.dp), label = tr("Price inside the 24 hour range, {0} to {1}", number(q.low, 0), number(q.high, 0)))
                Say(number(q.high, 0), Type.body)
            }
        }
    }
}

/** How far the next generation is. Opens the evolution. */
@Composable
fun EvolutionPill(stage: Stage, d: ArenaState, fit: Fit, modifier: Modifier = Modifier) {
    val e = d.evolution
    val round = fit.hand // only the ring, with the generation in it
    var box by remember { mutableStateOf<Rect?>(null) }
    val passed = if (e.enabled) 1f - e.nextSec.toFloat() / e.everySec else 0f
    val ring = @Composable {
        Box(contentAlignment = Alignment.Center) {
            Canvas(Modifier.size(34.dp)) {
                val line = Stroke(3.2.dp.toPx(), cap = StrokeCap.Round)
                val inset = Offset(line.width / 2, line.width / 2)
                val area = Size(size.width - line.width, size.height - line.width)
                drawArc(Color.White.copy(alpha = 0.2f), 0f, 360f, false, inset, area, style = line)
                if (passed > 0.002f) drawArc(ACCENT, -90f, 360f * passed, false, inset, area, style = line)
            }
            if (round) Say(d.generation.toString(), Type.smallBold)
        }
    }
    Row(
        modifier.whereabouts { box = it }.pane(Panes.pill, 26.dp).then(if (round) Modifier.named(tr("Evolution"), ring) else Modifier).tap(tr("Evolution")) { stage.open(Over.EVOLUTION, box) }.height(if (round) 48.dp else 52.dp).padding(start = if (round) 7.dp else 9.dp, end = if (round) 7.dp else 15.dp),
        Arrangement.spacedBy(9.dp), Alignment.CenterVertically,
    ) {
        ring()
        if (!round) Column {
            Say(tr("Generation {0}", d.generation), Type.h3, lines = 1)
            Say(if (e.running) tr("Testing small changes") else if (e.enabled) (if (fit.wide) tr("Next within {0}", span(e.nextSec)) else span(e.nextSec)) else tr("Automatic evolution is off"), Type.small, color = MUTED, lines = 1)
        }
    }
}

/** Tells where something is on the screen, in dp. */
@Composable
fun Modifier.whereabouts(tell: (Rect) -> Unit): Modifier {
    val scale = LocalDensity.current.density
    return onGloballyPositioned { val at = it.localToRoot(Offset.Zero); tell(Rect(at.x / scale, at.y / scale, (at.x + it.size.width) / scale, (at.y + it.size.height) / scale)) }
}

// --- Bars ------------------------------------------------------------------------------------------

@Composable
private fun NavItem(icon: String, name: String, on: Boolean, modifier: Modifier, act: () -> Unit) = Column(
    modifier.tap(name, act = act).semantics { selected = on }.clip(RoundedCornerShape(50)).then(if (on) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(60.dp) else Modifier),
    Arrangement.spacedBy(2.dp, Alignment.CenterVertically), Alignment.CenterHorizontally,
) { Icon(icon); Say(name, Type.nav, lines = 1) }

/** The way to everything. Wide screens have it at the left side. */
@Composable
fun Navigation(stage: Stage, fit: Fit, modifier: Modifier = Modifier) {
    val at = stage.pile.page
    @Composable
    fun items(each: Modifier) {
        NavItem("arena", tr("Arena"), !stage.news && at == Over.NONE, each) { stage.visit(false) }
        NavItem("news", tr("News"), stage.news && at == Over.NONE, each) { stage.visit(true) }
        if (!fit.large) NavItem("panel", tr(if (stage.news) "Direction" else "Market"), at == Over.PANEL, each) { stage.turnTo(Over.PANEL) } // pressed once more it stays, like all the others
        NavItem("find", tr("Find"), at == Over.FIND, each) { stage.turnTo(Over.FIND) }
        NavItem("settings", tr("Settings"), at == Over.SETTINGS, each) { stage.turnTo(Over.SETTINGS) }
    }
    if (fit.low) Column(modifier.pane(Panes.rail, 30.dp).width(62.dp).padding(5.dp), Arrangement.spacedBy(2.dp)) { items(Modifier.weight(1f).fillMaxWidth()) }
    else if (fit.wide) Column(modifier.pane(Panes.rail, 34.dp).width(72.dp).padding(6.dp), Arrangement.spacedBy(2.dp)) { items(Modifier.fillMaxWidth().height(58.dp)) }
    else Row(modifier.pane(Panes.rail, 30.dp).fillMaxWidth().padding(5.dp), Arrangement.spacedBy(2.dp)) { items(Modifier.weight(1f).fillMaxHeight()) }
}

/** Pause, the chart alone, and leaving. On a phone the first two stand next to the length of the candles, and the last in the settings. */
@Composable
fun Tools(stage: Stage, d: ArenaState, modifier: Modifier = Modifier) {
    Column(modifier.pane(Panes.rail, 25.dp).padding(4.dp)) {
        Round(if (d.paused) "play" else "pause", tr(if (d.paused) "Resume quotes" else "Pause quotes"), size = 42.dp, filled = d.paused) { stage.togglePause() }
        Round("eye", tr("Show only the chart"), size = 42.dp, filled = false) { stage.alone() }
        Round("power", tr("Save and exit"), size = 42.dp, filled = false, color = CAREFUL) { stage.ask(Question.EXIT) }
    }
}

/** An icon that is on or off. What it does now is said for a moment, as nothing else explains it. */
@Composable
private fun Flip(icon: String, name: String, on: Boolean, size: Dp, tell: () -> Unit, content: @Composable () -> Unit = { Icon(icon, 20.dp) }, act: () -> Unit) = Box(
    Modifier.named(name, content).tap(name) { act(); tell() }.semantics { contentDescription = name; selected = on }.size(size).clip(RoundedCornerShape(50)).then(if (on) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(60.dp) else Modifier),
    Alignment.Center,
) { content() }

/** The bar below the chart on a phone: the length of the candles, and everything else as icons. */
@Composable
fun HandControls(stage: Stage, d: ArenaState, wide: Dp, high: Dp, modifier: Modifier = Modifier) {
    val look = stage.look
    val order = stage.ordering
    val fits = if (order) look.fitTicket else look.fitOrders
    val each = high - 8.dp
    var said by remember { mutableStateOf("" to 0) }
    var shown by remember { mutableStateOf(false) }
    LaunchedEffect(said) { if (said.second > 0) { shown = true; delay(1500); shown = false } }
    fun tell(text: String) { said = text to said.second + 1 }
    Box(modifier) {
        Layer(shown, Modifier.align(Alignment.TopCenter).offset(y = (-34).dp)) { Box(Modifier.height(27.dp).clip(RoundedCornerShape(50)).background(Color(8, 28, 40, 215)).padding(horizontal = 13.dp), Alignment.Center) { Say(said.first, Type.smallBold, lines = 1) } }
        Row(Modifier.pane(Panes.controls, high / 2).fillMaxWidth().height(high).padding(4.dp), Arrangement.spacedBy(3.dp), Alignment.CenterVertically) {
            Choice(tr("Candle length"), look.candleMinutes, listOf(1, 5, 15).map { it to if (wide < 300.dp) it.toString() else tr("{0} min#candle", it) }, Modifier.weight(1f).padding(end = 3.dp), each, Type.smallBold) { stage.choose(stage.look.copy(candleMinutes = it)) }
            Flip("fit", tr(if (order) "This order" else "All orders"), fits, each, { tell(tr(if (!fits) (if (order) "This order" else "All orders") else "Focus")) }) { stage.choose(if (order) stage.look.copy(fitTicket = !fits) else stage.look.copy(fitOrders = !fits)) }
            Flip("", tr("Averages"), look.averages, each, { tell(tr(if (!look.averages) "Average price of the last 9 and 21 candles" else "No averages")) }, {
                Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                    for ((color, n) in AVERAGES) Row(horizontalArrangement = Arrangement.spacedBy(3.dp), verticalAlignment = Alignment.CenterVertically) { Box(Modifier.size(7.dp, 2.5.dp).background(color, RoundedCornerShape(2.dp))); Say(n, Type.nav.size(9.5.sp, 11.sp), Modifier.width(14.dp)) }
                }
            }) { stage.choose(stage.look.copy(averages = !stage.look.averages)) }
            if (!order) {
                Flip("eye", tr("Show only the chart"), false, each, { }) { stage.alone() }
                Flip(if (d.paused) "play" else "pause", tr(if (d.paused) "Resume quotes" else "Pause quotes"), d.paused, each, { }) { stage.togglePause() }
            }
        }
    }
}

private val AVERAGES = listOf(Color(0xFFFFE9A8) to "9", Color(0xFFA9D4FF) to "21")

/** How long a candle is, and what the scale makes room for. Next to an order it stands above the order. */
@Composable
fun ChartControls(stage: Stage, fit: Fit, modifier: Modifier = Modifier) {
    val order = stage.ordering
    val look = stage.look
    val high = 40.dp
    val style = if (fit.wide && !fit.large) Type.smallBold.size(11.5.sp) else Type.smallBold
    Row(modifier.pane(Panes.controls, 26.dp).padding(5.dp), Arrangement.spacedBy(5.dp), Alignment.CenterVertically) {
        Choice(tr("Candle length"), look.candleMinutes, listOf(1, 5, 15).map { it to tr("{0} min#candle", it) }, Modifier.weight(1.12f), high, style) { stage.choose(stage.look.copy(candleMinutes = it)) }
        Choice(tr("Price scale"), if (order) look.fitTicket else look.fitOrders, listOf(false to tr("Focus"), true to tr(if (order) "This order" else "All orders")), Modifier.weight(1.2f), high, style) {
            stage.choose(if (order) stage.look.copy(fitTicket = it) else stage.look.copy(fitOrders = it))
        }
        val on = look.averages
        Row(
            Modifier.tap(tr("Averages")) { stage.choose(stage.look.copy(averages = !stage.look.averages)) }.semantics { contentDescription = tr("Average price of the last 9 and 21 candles"); selected = on }
                .height(high).clip(RoundedCornerShape(50)).then(if (on) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(60.dp) else Modifier).padding(horizontal = 9.dp),
            Arrangement.spacedBy(4.dp), Alignment.CenterVertically,
        ) {
            for ((color, n) in AVERAGES) {
                Box(Modifier.size(9.dp, 2.5.dp).background(color, RoundedCornerShape(2.dp)))
                Say(n, Type.smallBold)
            }
        }
    }
}

// --- Six seats ------------------------------------------------------------------------------------------

/** What a seat holds, in words. */
fun holds(row: SeatView): String = row.order?.let { if (it.side > 0) tr("Limit long {0}", eth(it.qty)) else tr("Limit short {0}", eth(it.qty)) }
    ?: if (row.side > 0) tr("Long {0}", eth(row.qty)) else if (row.side < 0) tr("Short {0}", eth(row.qty)) else tr(if (row.stopped) "Stopped after a 15% loss" else "No position")

/** Lights the rim of a card up once, whenever it was pressed. */
@Composable
private fun Modifier.flash(pressed: Int, color: Color, radius: Dp): Modifier {
    val light = remember { Animatable(0f) }
    LaunchedEffect(pressed) { if (pressed > 0 && !Motion.calm) { light.animateTo(1f, tween(160)); light.animateTo(0f, tween(740)) } }
    return drawWithContent {
        drawContent()
        if (light.value > 0f) for ((wide, alpha) in listOf(5f to 0.12f, 3f to 0.22f, 1.4f to 1f)) {
            val line = wide.dp.toPx()
            drawRoundRect(color.copy(alpha = alpha * light.value), Offset(line / 2, line / 2), Size(size.width - line, size.height - line), CornerRadius(radius.toPx() - line / 2), Stroke(line))
        }
    }
}

/** A bot. Pressed anywhere, its card unfolds into its details. */
@Composable
fun BotCard(stage: Stage, d: ArenaState, row: SeatView, modifier: Modifier = Modifier, more: Boolean = true, curve: Dp = 26.dp) {
    val look = SEATS.getValue(row.id)
    var box by remember { mutableStateOf<Rect?>(null) }
    var pressed by remember { mutableStateOf(0) }
    val field = d.field(stage.look.compete)
    Box(modifier.whereabouts { box = it; stage.flights.boxes[row.id] = it; stage.flights.spots[row.id] = Offset(it.left + 24, it.top + 24) }.pane(Panes.seat, 24.dp).flash(pressed, look.color, 24.dp)
        .tap(tr("{0} details", nameOf(row.id))) { pressed++; stage.details(row.id, box) }.clip(RoundedCornerShape(24.dp))) {
        EquityLine(row, Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(curve), 0.2f, 1.6.dp)
        Column(Modifier.fillMaxSize().padding(horizontal = 13.dp, vertical = 9.dp)) {
            Row(Modifier.height(26.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
                Bead(row.id, 25.dp)
                Say(nameOf(row.id), Type.h3, Modifier.weight(1f), lines = 1)
                Say(placeOf(row.id, field), Type.small, color = MUTED, lines = 1)
            }
            Row(Modifier.fillMaxWidth().padding(top = 2.dp), Arrangement.SpaceBetween) {
                Digits("$" + number(row.equity), Type.equity.size(18.sp, 23.sp), Modifier.alignByBaseline())
                Digits(percent(row.roiPct), Type.bold, Modifier.alignByBaseline(), tone(row.roiPct))
            }
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                Say(holds(row), Type.small, Modifier.weight(1f), lines = 1)
                if (row.side != 0) Digits(dollars(row.unrealized), Type.smallBold, color = tone(row.unrealized))
            }
            if (more) {
                if (row.side == 0) { if (!row.stopped) Say(heard(row.intent), Type.small, color = MUTED, lines = 1) }
                else Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Say(row.stop?.let { tr("Stop {0}", number(it, 0)) } ?: tr("No stop"), Type.small, color = MUTED, lines = 1)
                    Say(row.target?.let { tr("Target {0}", number(it, 0)) } ?: tr("No target, trails"), Type.small, color = MUTED, lines = 1)
                }
            }
        }
    }
}

/** What a seat holds, in one word. */
fun stance(row: SeatView): String = tr(if (row.order != null) "Limit" else if (row.side > 0) "Long" else if (row.side < 0) "Short" else if (row.stopped) "Stopped" else "Flat")

/** A bot on a phone: small enough that all five stand side by side. Its details open from it. */
@Composable
fun BotTile(stage: Stage, d: ArenaState, row: SeatView, modifier: Modifier = Modifier) {
    val look = SEATS.getValue(row.id)
    var box by remember { mutableStateOf<Rect?>(null) }
    var pressed by remember { mutableStateOf(0) }
    val place = nth(row.id, d.field(stage.look.compete))
    Box(modifier.whereabouts { box = it; stage.flights.boxes[row.id] = it; stage.flights.spots[row.id] = Offset(it.center.x, it.top + 22) }.pane(Panes.seat, 20.dp).flash(pressed, look.color, 20.dp)
        .tap(tr("{0} details", nameOf(row.id))) { pressed++; stage.details(row.id, box) }.clip(RoundedCornerShape(20.dp))) {
        EquityLine(row, Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(13.dp), 0.25f, 1.4.dp)
        Column(Modifier.fillMaxSize().padding(top = 6.dp, bottom = 14.dp), Arrangement.SpaceBetween, Alignment.CenterHorizontally) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) { Bead(row.id, 25.dp); Say(place.toString(), Type.smallBold, color = MUTED, lines = 1) }
            Digits(percent(row.roiPct), Type.smallBold.size(if (abs(row.roiPct) >= 10) 11.5.sp else 13.sp), color = tone(row.roiPct))
            Say(stance(row), Type.small.size(11.5.sp, 14.sp), color = if (row.side > 0) UP else if (row.side < 0) DOWN else MUTED, lines = 1)
        }
    }
}

/** The bots as lines of one pane, beside the chart of a phone on its side. */
@Composable
fun BotLines(stage: Stage, d: ArenaState, modifier: Modifier = Modifier) {
    val rows = d.bots.sortedByDescending { it.equity }
    val field = d.field(stage.look.compete)
    Column(modifier.pane(Panes.panel, 24.dp).padding(horizontal = 6.dp, vertical = 5.dp)) {
        rows.forEachIndexed { i, row ->
            key(row.id) {
                var box by remember { mutableStateOf<Rect?>(null) }
                if (i > 0) Rule()
                Row(
                    Modifier.weight(1f).whereabouts { box = it; stage.flights.boxes[row.id] = it; stage.flights.spots[row.id] = Offset(it.left + 20, it.center.y) }
                        .tap(tr("{0} details", nameOf(row.id))) { stage.details(row.id, box) }.fillMaxWidth().padding(horizontal = 8.dp),
                    Arrangement.spacedBy(10.dp), Alignment.CenterVertically,
                ) {
                    Bead(row.id, 25.dp)
                    Column(Modifier.weight(1f)) {
                        Say(nameOf(row.id), Type.h3.size(14.sp, 18.sp), lines = 1)
                        Say(if (row.side != 0 || row.order != null) holds(row) else tr("{0}, {1}", placeOf(row.id, field), stance(row)), Type.small.size(12.sp, 15.sp), color = MUTED, lines = 1)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Digits(percent(row.roiPct), Type.bold.size(14.sp, 18.sp), color = tone(row.roiPct))
                        Digits("$" + number(row.equity, 0), Type.small.size(12.sp, 15.sp), color = MUTED)
                    }
                }
            }
        }
    }
}

/** The sixth seat: the user. Covered until the user joins the bots. */
@Composable
fun YourCard(stage: Stage, d: ArenaState, high: Dp, modifier: Modifier = Modifier, spot: (Rect) -> Unit = {}) {
    val you = d.you
    val cover = stage.locked
    var box by remember { mutableStateOf<Rect?>(null) }
    var pressed by remember { mutableStateOf(0) }
    val field = d.field(stage.look.compete)
    val veil = remember { Animatable(if (cover) 1f else 0f) }
    val letters = LocalDensity.current.fontScale
    val width = (box?.width ?: 400f) / letters // as wide as this in letters of the usual size
    val narrow = width < 330f // beside the chart of a phone on its side
    val tiny = width < 270f // and of a small one
    val deals = (if (narrow) 126f else if (width < 345f) 136f else 154f) * letters.coerceAtLeast(1f) // the two buttons
    val cents = ((box?.width ?: 400f) - 32 - deals) / letters >= 164f // $100,000.00 and the per cent beside it
    LaunchedEffect(cover) { veil.animateTo(if (cover) 1f else 0f, tween(if (Motion.calm) 0 else 500)) }
    Box(modifier.whereabouts { box = it; spot(it); stage.flights.boxes[YOU] = it; stage.flights.spots[YOU] = Offset(it.left + 60, it.top + 50) }.pane(Panes.you, 24.dp).flash(pressed, SEATS.getValue(YOU).color, 24.dp).height(high)) {
        Row(
            Modifier.fillMaxSize().then(if (Build.VERSION.SDK_INT >= 31) Modifier.blur((7 * veil.value).dp) else Modifier).alpha(1 - veil.value * (if (Build.VERSION.SDK_INT >= 31) 0.5f else 0.88f))
                .then(if (cover) Modifier.clearAndSetSemantics { } else Modifier).padding(start = 13.dp, end = 9.dp, top = 9.dp, bottom = 9.dp),
            Arrangement.spacedBy(10.dp),
        ) {
            Column(Modifier.weight(1f).fillMaxHeight().tap(tr("Your details"), enabled = !cover) { pressed++; stage.details(YOU, box) }, Arrangement.SpaceBetween) {
                Row(Modifier.height(24.dp), Arrangement.spacedBy(7.dp), Alignment.CenterVertically) {
                    Bead(YOU, 24.dp)
                    Say(if (narrow) nameOf(YOU) else titleOf(YOU), Type.h3, lines = 1)
                    Spacer(Modifier.weight(1f))
                    if (!cover) Ranked(stage, placeOf(YOU, field), !tiny)
                }
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Digits("$" + number(you.equity, if (narrow || !cents) 0 else 2), Type.equity.size(18.sp, 23.sp), Modifier.alignByBaseline())
                    if (!tiny) Digits(percent(you.roiPct), Type.bold, Modifier.padding(start = 6.dp).alignByBaseline(), tone(you.roiPct))
                }
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Say(if (tiny) stance(you) else you.order?.let { "${holds(you)} · ${number(it.price)}" } ?: holds(you), Type.small, Modifier.weight(1f), lines = 1)
                    if (you.side != 0) Digits(dollars(you.unrealized), Type.smallBold, color = tone(you.unrealized))
                }
            }
            Row(Modifier.width(deals.dp).fillMaxHeight(), Arrangement.spacedBy(6.dp)) {
                val each = Modifier.weight(1f).fillMaxHeight()
                if (you.side != 0 || you.order != null) {
                    Deal(tr("Change"), null, Color.White.copy(alpha = 0.14f), TEXT, each, !cover) { stage.newOrder() }
                    Deal(tr(if (you.order != null) "Cancel" else "Close#position"), null, Color(0xFFEAF6F8), Color(0xFF0F2733), each, !cover && stage.busy.isEmpty()) { if (you.order != null) stage.cancelOrder() else stage.closePosition(100) }
                } else for ((side, name, price, color) in listOf(Offer(-1, "Short", d.quote.bid, DOWN), Offer(1, "Long", d.quote.ask, UP))) {
                    Deal(tr(name), if (price > 0) number(price) else tr("No price"), color.copy(alpha = 0.26f), TEXT, each, !cover && !you.stopped && price > 0) { stage.newOrder(side) }
                }
            }
        }
        if (cover) Row(
            Modifier.fillMaxSize().tap(tr("Join the trading contest with the bots")) { stage.join() }.padding(horizontal = 18.dp),
            Arrangement.spacedBy(14.dp, Alignment.CenterHorizontally), Alignment.CenterVertically,
        ) {
            Box(Modifier.height(44.dp).clip(RoundedCornerShape(50)).background(Color(0xFFEAF6F8)).padding(horizontal = 24.dp), Alignment.Center) { Say(tr("Join"), Type.h2, color = Color(0xFF0F2733), lines = 1) }
            Say(tr("Join the trading contest with the bots"), Type.body, Modifier.weight(1f, fill = false))
        }
    }
}

private data class Offer(val side: Int, val name: String, val price: Double, val color: Color)

@Composable
private fun Deal(title: String, text: String?, color: Color, ink: Color, modifier: Modifier, enabled: Boolean, act: () -> Unit) = Column(
    modifier.tap(enabled = enabled, act = act).clip(RoundedCornerShape(17.dp)).background(color).lit(17.dp), Arrangement.Center, Alignment.CenterHorizontally,
) {
    Say(title, Type.h3.size(14.sp, 19.sp), color = ink, lines = 1)
    text?.let { Say(it, Type.small, color = ink, lines = 1) }
}

/** Ticked while the user is ranked among the bots, and next to it the place. It changes nothing else. */
@Composable
private fun Ranked(stage: Stage, place: String, named: Boolean) {
    val on = stage.look.compete
    Row(
        (if (named) Modifier else Modifier.named(tr("In the ranking")) { Icon("check", 20.dp, if (on) ACCENT else MUTED, 3f) }).tap(tr(if (on) "Leave the ranking" else "Enter the ranking"), role = Role.Checkbox) { stage.rank(!on) }
            .semantics { contentDescription = tr("In the ranking"); toggleableState = ToggleableState(on) }.height(26.dp),
        Arrangement.spacedBy(5.dp), Alignment.CenterVertically,
    ) {
        Box(Modifier.size(17.dp).clip(RoundedCornerShape(5.dp)).background(if (on) ACCENT else WELL).lit(5.dp), Alignment.Center) { if (on) Icon("check", 15.dp, INK, 3f) }
        if (named) Swap(if (on) place else tr("No rank")) { Say(it, Type.small, color = if (on) TEXT else MUTED, lines = 1) }
    }
}

// --- What stands on the picture -----------------------------------------------------------------------------

/** Puts something so that this point of the picture is at the given part of it. It moves with the picture. */
fun Modifier.pinned(acrossPart: Float, downPart: Float, at: () -> Pair<Offset, Float>?): Modifier = layout { it, _ ->
    val part = it.measure(Constraints())
    layout(0, 0) {
        val (spot, size) = at() ?: return@layout
        part.placeWithLayer((spot.x.dp.toPx() - part.width * acrossPart).roundToInt(), (spot.y.dp.toPx() - part.height * downPart).roundToInt()) { scaleX = size; scaleY = size }
    }
}

/** Beads of the open trades, the newest price, and the candle under the finger. */
@Composable
fun OnChart(stage: Stage, d: ArenaState, hand: Boolean) {
    val chart = stage.chart
    for (mark in stage.marks(d)) key(mark.id) {
        Bead(mark.id, 28.dp, Modifier.pinned(0.5f, 0.5f) {
            Motion.tick
            stage.flights.aloft(mark.id) ?: if (chart.ready) chart.place(mark).let { Offset(it.first, it.second) to 1f } else null
        }.tap(tr("{0} entered at {1}", nameOf(mark.id), number(mark.price))) { stage.seat = mark.id }, ring = Color.White.copy(alpha = if (stage.seat == mark.id) 0.95f else 0.6f), wide = if (stage.seat == mark.id) 2.6.dp else 1.4.dp)
    }
    val wide = if (hand) 70.dp else 76.dp
    Box(Modifier.pinned(0f, 0.5f) { Motion.tick; if (chart.ready) chart.price.let { Offset(it.first + chart.scale - wide.value / 2, it.second) to 1f } else null }.pane(Panes.now, 15.dp).size(wide, 30.dp), Alignment.Center) {
        Digits(number(d.quote.price), Type.bold.size(((if (hand) 13f else 13.5f) / LocalDensity.current.fontScale.coerceAtLeast(1f)).sp).copy(fontWeight = FontWeight(650)), color = INK)
    }
}

/** Moves a part of the screen to a height of its own. On a screen of another size it stands there at once. */
@Composable
fun Modifier.at(y: Float, fit: Fit): Modifier {
    val place = remember(fit.w, fit.h) { Animatable(y) }
    LaunchedEffect(place, y) { if (place.value == 0f) place.snapTo(y) else place.animateTo(y, tween(if (Motion.calm) 0 else 900, easing = EASE)) }
    return offset { IntOffset(0, place.value.dp.toPx().roundToInt()) }
}
