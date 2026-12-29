package com.tradebot0.nativeapp.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.data.ArenaState
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.round

/* The order: everything up to the price, and then the price between the two ways it can go. */

/** Where the number that is being typed ends, in dp from the top of the order; 0 when none is. */
class Typed { var foot by mutableStateOf(0f); var order: LayoutCoordinates? = null }
val LocalTyped = staticCompositionLocalOf { Typed() }

/** A number that rolls to its new value. Typing replaces it, applied with Done or when it loses the focus. */
@Composable
fun NumberField(label: String, value: Double, places: Int, modifier: Modifier = Modifier, unit: String = "", style: TextStyle = Type.h3, sunken: Boolean = true, put: (Double) -> Unit) {
    val focus = LocalFocusManager.current
    var typing by remember { mutableStateOf(false) }
    var text by remember { mutableStateOf(TextFieldValue()) }
    val now = number(value, places)
    val typed = LocalTyped.current
    var foot by remember { mutableStateOf(0f) }
    LaunchedEffect(typing, foot) { if (typing) typed.foot = foot }
    val scale = LocalDensity.current.density
    Box(modifier.onGloballyPositioned { me -> typed.order?.takeIf { it.isAttached }?.let { foot = it.localPositionOf(me, Offset(0f, me.size.height.toFloat())).y / scale } }.height(40.dp).then(if (sunken) Modifier.sunken(60.dp) else Modifier), Alignment.Center) {
        if (!typing) Digits(now + unit, style)
        BasicTextField(
            text, { text = it }, Modifier.fillMaxWidth().alpha(if (typing) 1f else 0f).semantics { contentDescription = label }.onFocusChanged {
                if (it.isFocused && !typing) { typing = true; text = TextFieldValue(now, TextRange(0, now.length)) }
                else if (!it.isFocused && typing) {
                    typing = false
                    typed.foot = 0f
                    val v = text.text.filter { c -> c.isDigit() || c == '.' }.toDoubleOrNull() ?: 0.0
                    if (v > 0 && text.text != now) put(v)
                }
            },
            textStyle = style.copy(textAlign = TextAlign.Center), singleLine = true, cursorBrush = SolidColor(TEXT),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
        )
    }
}

private val STOPS = listOf(0.0, 0.5, 1.0, 2.0) // in percent
private val TARGETS = listOf(0.0, 1.0, 2.0, 4.0)

@Composable
private fun Setting(title: String, text: String, color: Color = MUTED, dense: Boolean = false, wide: Dp = 206.dp, control: @Composable (Modifier) -> Unit) = if (dense) Column(Modifier.fillMaxWidth(), Arrangement.spacedBy(3.dp)) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), Arrangement.spacedBy(8.dp)) { Say(title, Type.smallBold, lines = 1); Say(text, Type.small, Modifier.weight(1f), color, TextAlign.End, 1) }
    control(Modifier.fillMaxWidth())
} else Row(Modifier.fillMaxWidth().heightIn(min = 40.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
    Column(Modifier.weight(1f)) { Say(title, Type.h3, lines = 1); Say(text, Type.small, color = color, lines = 1) }
    control(Modifier.width(wide))
}

/** dense: in two columns, for a phone on its side. hand: short settings side by side, so that a phone keeps room for the chart above. tiny: only the most important words. */
@Composable
fun OrderPanel(stage: Stage, d: ArenaState, most: Dp, modifier: Modifier = Modifier, dense: Boolean = false, hand: Boolean = false, tiny: Boolean = false) {
    val r = stage.reckon() ?: return
    val you = d.you
    val title = tr(if (r.t.held != 0) "Your position" else if (you.order != null) "Your limit order" else if (stage.first) "Your first trade" else "New order")
    val typed = LocalTyped.current
    val note = if (stage.first) tr("It takes you into the ranking") else tr("Cash \${0}", number(you.cash))
    Column(modifier.onGloballyPositioned { typed.order = it }.heightIn(max = most).padding(horizontal = if (dense) 14.dp else 16.dp).padding(top = if (dense) 9.dp else 12.dp, bottom = 5.dp), Arrangement.spacedBy(if (dense) 6.dp else 7.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            Button(tr("Return"), kind = Kind.MAIN, high = if (dense) 34.dp else 40.dp, lead = "back") { stage.back() }
            if (dense) Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { if (!tiny) Say(note, Type.small, Modifier.alignByBaseline(), color = MUTED, lines = 1); Say(title, Type.h2, Modifier.alignByBaseline(), lines = 1) }
            else Column(horizontalAlignment = Alignment.End) { Say(title, Type.h2); Say(note, Type.small, color = MUTED) }
        }
        if (r.t.held != 0) Position(stage, d, r, dense, hand, tiny, hand && most < 400.dp) else Offer(stage, d, r, dense, hand || tiny, dense)
    }
}

@Composable
private fun Note(stage: Stage, r: Reckoning, otherwise: String, dense: Boolean = false) {
    val no = stage.said.ifEmpty { r.wrong }
    if (dense && no.isEmpty() && otherwise.isEmpty()) return
    val room = with(LocalDensity.current) { 34.sp.toDp() } // two lines: the prices in it change all the time
    Box(Modifier.fillMaxWidth().heightIn(min = if (dense) 22.dp else room), Alignment.Center) { Say(if (no.isEmpty()) otherwise else heard(no), Type.small, color = if (no.isEmpty()) MUTED else WARN, align = TextAlign.Center) }
}

@Composable
private fun ColumnScope.Offer(stage: Stage, d: ArenaState, r: Reckoning, dense: Boolean, brief: Boolean, low: Boolean) {
    val hand = brief && !low
    val t = r.t
    val price = d.quote.price
    val high = if (dense) 34.dp else if (hand) 36.dp else 40.dp
    val above = dense || hand // the name of a setting stands above it
    /** How far away a level is, unless it is one of the distances to choose from, which shows it already, and there is little room. */
    fun reach(part: Double, at: Double, known: List<Double>) = if (part <= 0) (if (brief) "" else tr("None")) else if (brief && part in known) dollars(r.result(at)) else if (brief) tr("{0}, {1}", dollars(r.result(at)), short(part, 2) + "%") else tr("{0}, {1}% away", dollars(r.result(at)), short(part, 2))
    @Composable
    fun size() = Setting(tr("Size"), wide = if (hand) 150.dp else 206.dp, text = tr("\${0}, {1}% of equity", number(r.value, 0), number(r.value / d.you.equity * 100, 0)), dense = dense) {
        NumberField(tr("Size in ETH"), r.qty, if (abs(r.qty * 100 - round(r.qty * 100)) > 1e-6) 4 else 2, it.height(high), " ETH") { v -> stage.change(t.copy(qty = round(v * 1e4) / 1e4, share = 0)) }
    }
    @Composable
    fun share() = Choice(tr("Share of your equity"), t.share, listOf(10, 25, 50, CAP).map { it to "$it%" }, Modifier.fillMaxWidth(), high) { stage.change(stage.ticket!!.copy(share = it)) }
    @Composable
    fun leverage() = Setting(tr("Leverage"), number(r.value / t.leverage, 0).let { if (brief) tr("\${0} locked", it) else tr("Locks \${0} of cash", it) }, dense = above) { Choice(tr("Leverage"), t.leverage, listOf(1, 2, 3).map { v -> v to "${v}x" }, it, high) { v -> stage.change(stage.ticket!!.copy(leverage = v)) } }
    @Composable
    fun stop() = Setting(tr("Stop loss"), reach(t.stop, r.stop, STOPS), if (t.stop > 0) DOWN else MUTED, above) { Choice(tr("Stop loss"), t.stop, STOPS.map { v -> v to if (v == 0.0) tr("Off") else short(v, 1) + "%" }, it, high) { v -> stage.change(stage.ticket!!.copy(stop = v)) } }
    @Composable
    fun target() = Setting(tr("Take profit"), reach(t.target, r.target, TARGETS), if (t.target > 0) UP else MUTED, above) { Choice(tr("Take profit"), t.target, TARGETS.map { v -> v to if (v == 0.0) tr("Off") else short(v, 1) + "%" }, it, high) { v -> stage.change(stage.ticket!!.copy(target = v)) } }
    @Composable
    fun kind() = Setting(tr("Price"), if (brief) "" else tr(if (t.limit > 0) "Your own" else "Follows the market"), dense = above) {
        Choice(tr("Order type"), t.limit > 0, listOf(false to tr("Market#order"), true to tr("Limit")), it, high) { own -> stage.change(stage.ticket!!.copy(limit = if (own) round(price * 2) / 2 else 0.0)) }
    }
    val scroll = Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState())
    if (dense) Row(scroll, Arrangement.spacedBy(12.dp)) {
        Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp)) { size(); share(); leverage() }
        Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp)) { stop(); target(); kind() }
    } else if (hand) Column(scroll, Arrangement.spacedBy(8.dp)) {
        size()
        share()
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Box(Modifier.weight(1f)) { leverage() }; Box(Modifier.weight(1f)) { kind() } }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { Box(Modifier.weight(1f)) { stop() }; Box(Modifier.weight(1f)) { target() } }
    } else Column(scroll, Arrangement.spacedBy(7.dp)) { size(); share(); leverage(); stop(); target(); kind() }
    Row(Modifier.fillMaxWidth().height(if (dense) 60.dp else if (hand) 68.dp else 74.dp).sunken(37.dp, Color(4, 16, 24, 96)).padding(if (dense) 5.dp else 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Go(stage, r, -1, tr("Short"), tr("Price falls"), Color(0xFFFFB39A))
        NumberField(tr("Price"), if (t.limit > 0) t.limit else price, 2, Modifier.weight(1f), style = Type.h1.size(21.sp), sunken = false) { stage.change(t.copy(limit = round(it * 100) / 100)) }
        Go(stage, r, 1, tr("Long"), tr("Price rises"), Color(0xFF86E6C6))
    }
    Note(stage, r, if (t.limit > 0 && t.limit != price) tr(if (t.limit < price) "Long waits until the price falls to {0}, short fills right away" else "Short waits until the price rises to {0}, long fills right away", number(t.limit))
    else tr("Fee \${0}. Short fills at {1}, long at {2}", number(r.value * FEE), number(stage.priceFor(-1)), number(stage.priceFor(1))), dense)
}

/** Pressing one of them trades. */
@Composable
private fun Go(stage: Stage, r: Reckoning, side: Int, name: String, text: String, color: Color) {
    var at by remember { mutableStateOf(0f to 0f) }
    val finger = remember { MutableInteractionSource() }
    val pressed by finger.collectIsPressedAsState()
    LaunchedEffect(pressed) { stage.ticket?.let { if (pressed && it.side != side) stage.change(it.copy(side = side)) } } // its stop and target show while the finger is down
    Column(
        Modifier.whereabouts { at = it.center.x to it.center.y }.tap(enabled = r.wrong.isEmpty() && stage.busy.isEmpty(), source = finger) { stage.send(side, at) }.width(100.dp).fillMaxHeight().clip(RoundedCornerShape(34.dp)).background(color).lit(34.dp),
        Arrangement.Center, Alignment.CenterHorizontally,
    ) { Say(name, Type.h1, color = INK, lines = 1); Say(text, Type.small, color = INK, lines = 1) }
}

@Composable
private fun ColumnScope.Position(stage: Stage, d: ArenaState, r: Reckoning, dense: Boolean, hand: Boolean, tiny: Boolean, short: Boolean) {
    val t = r.t
    val you = d.you
    val held = t.held
    val price = d.quote.price
    val free = stage.busy.isEmpty()
    @Composable
    fun result() {
        val words = tr(if (held > 0) "Long {0} from {1}, {2}" else "Short {0} from {1}, {2}", eth(you.qty), number(r.entry), lever(you.leverage))
        @Composable
        fun sum(size: Int) = Digits(dollars(you.unrealized), Type.price.size(size.sp, (size * 1.2).sp), Modifier.whereabouts { stage.flights.spots["result"] = Offset(it.center.x, it.center.y) }, tone(you.unrealized))
        if (hand) Row(Modifier.fillMaxWidth().padding(top = 2.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) { Say(words, Type.body, Modifier.weight(1f)); sum(32) }
        else Column { Say(words, if (dense) Type.small else Type.body); sum(if (dense) 32 else 38) }
    }
    @Composable
    fun guard(title: String, label: String, level: Double, way: Int, put: (Double) -> Ticket) {
        val result = if (level <= 0) tr("None") else if (tiny) dollars(r.result(level)) else tr("{0}, {1}% away", dollars(r.result(level)), number(abs(level / price - 1) * 100))
        val color = if (level > 0) tone(r.result(level), MUTED) else MUTED
        @Composable
        fun switch() = Toggle(title, level > 0) { stage.change(put(if (level > 0) 0.0 else round(price * (1 + way * held * 0.01) * 2) / 2)) }
        @Composable
        fun field(modifier: Modifier) = NumberField(label, level, 2, modifier) { stage.change(put(round(it * 100) / 100)) }
        if (dense) Setting(title, result, color, true) { Row(it.height(40.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) { switch(); if (level > 0) field(Modifier.weight(1f)) } }
        else Row(Modifier.fillMaxWidth().heightIn(min = 44.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
            switch()
            Column(Modifier.weight(1f)) { Say(title, Type.h3, lines = 1); Say(result, Type.small, color = color, lines = 1) }
            if (level > 0) field(Modifier.width(128.dp))
        }
    }
    @Composable
    fun stop() = guard(tr("Stop loss"), tr("Stop loss price"), t.stop, -1) { stage.ticket!!.copy(stop = it) }
    @Composable
    fun target() = guard(tr("Take profit"), tr("Take profit price"), t.target, 1) { stage.ticket!!.copy(target = it) }
    @Composable
    fun save() = Button(tr("Save stop and target"), Modifier.fillMaxWidth(), enabled = r.wrong.isEmpty() && free, style = if (dense) Type.bold else Type.h3, high = if (dense) 40.dp else if (hand) 42.dp else 46.dp, pad = if (dense) 8.dp else 18.dp) { stage.saveLevels() }
    @Composable
    fun part() = Setting(tr("Close#position"), tr(if (dense) "After fees" else "At the price now"), dense = dense) { Choice(tr("How much to close"), t.part, listOf(25 to "25%", 50 to "50%", 100 to tr("All")), it) { v -> stage.change(stage.ticket!!.copy(part = v)) } }
    @Composable
    fun close() {
        val result = dollars(r.result(stage.priceFor(-held)) * t.part / 100)
        val words = if (dense) (if (t.part == 100) tr("Close all, {0}", result) else tr("Close {1}%, {0}", result, t.part)) else if (t.part == 100) tr("Close all, {0} after fees", result) else tr("Close {1}%, {0} after fees", result, t.part)
        Button(words, Modifier.fillMaxWidth(), Kind.MAIN, if (dense) Type.h3 else Type.h2, enabled = free, high = 50.dp, pad = if (dense) 8.dp else 18.dp) { stage.closePosition(t.part) }
    }
    val scroll = Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState())
    if (dense) Row(scroll.padding(top = 6.dp, bottom = 8.dp), Arrangement.spacedBy(14.dp)) {
        Column(Modifier.weight(1f), Arrangement.spacedBy(12.dp)) { result(); part(); close() }
        Column(Modifier.weight(1f), Arrangement.spacedBy(9.dp)) { stop(); target(); save() }
    } else {
        Column(scroll, Arrangement.spacedBy(if (hand) 8.dp else 10.dp)) { result(); stop(); target(); if (!short || t.stop != (you.stop ?: 0.0) || t.target != (you.target ?: 0.0)) save(); part() } // a small phone shows it once there is something to save
        close()
    }
    if (hand) Spacer(Modifier.height(4.dp))
    Note(stage, r, "", dense || hand)
}

// --- The levels of the order on the chart --------------------------------------------------------------

/** Tags to drag: the entry, the stop and the target. Dragging the entry makes it a limit. */
@Composable
fun Handles(stage: Stage) {
    val chart = stage.chart
    val r = stage.reckon() ?: return
    val t = r.t
    val seen = t.held != 0 || t.side != 0
    val levels = listOf(r.entry, r.stop.takeIf { seen && it > 0 }, r.target.takeIf { seen && it > 0 })
    listOf(Triple("limit", if (t.limit > 0) "Limit" else "Entry", TEXT), Triple("stop", "Stop", DOWN), Triple("target", "Target", UP)).forEachIndexed { i, (name, word, color) ->
        val level = levels[i] ?: return@forEachIndexed
        val moves = i > 0 || t.held == 0
        val latest by rememberUpdatedState(stage.reckon())
        val tops by rememberUpdatedState(levels)
        Row(
            Modifier.pinned(1f, 0.5f) {
                Motion.tick
                if (!chart.ready) null else chart.handles(tops, 34f)[i]?.let { Offset(chart.price.first - chart.editWidth() - 6, it) to 1f }
            }.then(if (!moves) Modifier else Modifier.pointerInput(name) {
                var y = 0f
                detectVerticalDragGestures(
                    onDragStart = { y = chart.handles(tops, 34f)[i] ?: 0f; chart.hold(true); stage.dragging = name },
                    onDragEnd = { chart.hold(false); stage.dragging = "" }, onDragCancel = { chart.hold(false); stage.dragging = "" },
                ) { change, by ->
                    change.consume()
                    val now = latest ?: return@detectVerticalDragGestures
                    y += by / density
                    val at = round(chart.priceAt(y) * 2) / 2
                    fun away(sign: Int) = if (now.t.held != 0) at else max(0.05, (at / now.entry - 1) * now.way * sign * 100)
                    stage.change(when (name) { "limit" -> now.t.copy(limit = at); "stop" -> now.t.copy(stop = away(-1)); else -> now.t.copy(target = away(1)) })
                }
            }).height(30.dp).clip(RoundedCornerShape(15.dp)).background(Color(8, 28, 40, 220)).lit(15.dp, 0.6f).padding(horizontal = 10.dp),
            Arrangement.spacedBy(6.dp), Alignment.CenterVertically,
        ) {
            if (moves) androidx.compose.foundation.Canvas(Modifier.width(7.dp).height(12.dp)) {
                for (x in 0..1) for (y in 0..2) drawCircle(color, 1.2.dp.toPx(), Offset(size.width * (0.2f + x * 0.6f), size.height * (0.12f + y * 0.38f)))
            }
            Say("${tr(word)} ${number(level)}", Type.smallBold, color = color, lines = 1)
        }
    }
}
