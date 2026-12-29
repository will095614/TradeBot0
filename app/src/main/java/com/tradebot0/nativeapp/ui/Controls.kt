package com.tradebot0.nativeapp.ui

import android.graphics.Paint
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.awaitHorizontalTouchSlopOrCancellation
import androidx.compose.foundation.gestures.horizontalDrag
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.geometry.Rect
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.FirstBaseline
import androidx.compose.ui.layout.LastBaseline
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.tradebot0.nativeapp.data.SeatView
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sign

// --- Icons ---------------------------------------------------------------------------------

private val ICONS = mapOf(
    "arena" to "M7 4v3M7 14v4M4.8 7h4.4v7H4.8zM17 6v3M17 16v4M14.8 9h4.4v7h-4.4z",
    "news" to "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h3.5",
    "find" to "M4.5 11a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0-13 0M16 16l4 4",
    "play" to "M8 5.5v13l10.5-6.5z", "pause" to "M9 6v12M15 6v12",
    "eye" to "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0",
    "hidden" to "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM9.2 12a2.8 2.8 0 1 0 5.6 0a2.8 2.8 0 1 0-5.6 0M4.5 19.5l15-15",
    "settings" to "M4 7.5h8.8M17.2 7.5H20M4 16.5h2.8M11.2 16.5H20M12.8 7.5a2.2 2.2 0 1 0 4.4 0a2.2 2.2 0 1 0-4.4 0M6.8 16.5a2.2 2.2 0 1 0 4.4 0a2.2 2.2 0 1 0-4.4 0",
    "fit" to "M4 4h16M4 20h16M12 7.5v9M9 10l3-3 3 3M9 14l3 3 3-3",
    "panel" to "M4 5h16v14H4zM4 14h16", "power" to "M12 3.5v8M7 6.3a7.5 7.5 0 1 0 10 0", "close" to "M6 6l12 12M18 6L6 18",
    "down" to "M6 9.5l6 6 6-6", "right" to "M9.5 6l6 6-6 6", "back" to "M14.5 6l-6 6 6 6", "open" to "M8 16L16 8M9.5 8H16v6.5", "check" to "M5.5 12.5l4.5 4.5 9-10",
    "again" to "M19.5 12a7.5 7.5 0 1 1-2.4-5.5M19.8 3.6v4.2h-4.2",
    "save" to "M12 4v11M7.5 11l4.5 4.5 4.5-4.5M5 19.5h14", "link" to "M10 6H6v12h12v-4M13 5h6v6M19 5l-9 9",
)
private val paths = HashMap<String, Path>()

@Composable
fun Icon(name: String, size: Dp = 22.dp, color: Color = TEXT, line: Float = 1.8f, modifier: Modifier = Modifier) {
    val path = remember(name) { paths.getOrPut(name) { PathParser().parsePathString(ICONS.getValue(name)).toPath() } }
    Canvas(modifier.size(size)) {
        scale(this.size.width / 24f, Offset.Zero) {
            if (name == "play") drawPath(path, color)
            drawPath(path, color, style = Stroke(line, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

// --- Buttons ------------------------------------------------------------------------------------

enum class Kind { PLAIN, FILLED, MAIN }

/** A button with round ends. */
@Composable
fun Button(
    text: String, modifier: Modifier = Modifier, kind: Kind = Kind.FILLED, style: TextStyle = Type.h3, color: Color? = null, enabled: Boolean = true, high: Dp = 46.dp, lead: String? = null, end: String? = null, pad: Dp = 18.dp, act: () -> Unit,
) {
    val ink = color ?: if (kind == Kind.MAIN) Color(0xFF0F2733) else TEXT
    val shape = RoundedCornerShape(50)
    Row(
        modifier.tap(enabled = enabled, act = act).height(high).clip(shape)
            .then(when (kind) { Kind.MAIN -> Modifier.background(Color(0xFFEAF6F8)); Kind.FILLED -> Modifier.background(Color.White.copy(alpha = 0.12f)).lit(60.dp); Kind.PLAIN -> Modifier })
            .padding(horizontal = pad),
        Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally), Alignment.CenterVertically,
    ) {
        lead?.let { Icon(it, 17.dp, ink, 2.2f) }
        Say(text, style, color = ink, lines = 1, align = TextAlign.Center)
        end?.let { Icon(it, 15.dp, ink, 2.2f) }
    }
}

/** A round button with an icon. */
@Composable
fun Round(icon: String, label: String, modifier: Modifier = Modifier, size: Dp = 44.dp, filled: Boolean = true, color: Color = TEXT, act: () -> Unit) = Box(
    modifier.named(label) { Icon(icon, 20.dp, color) }.tap(label, act = act).semantics { contentDescription = label }.size(size).clip(CircleShape).then(if (filled) Modifier.background(Color.White.copy(alpha = 0.12f)).lit(60.dp) else Modifier),
    Alignment.Center,
) { Icon(icon, 20.dp, color) }

// --- Rolling digits ---------------------------------------------------------------------------------

private fun amount(text: String) = text.replace('\u2212', '-').filter { it.isDigit() || it == '.' || it == '-' }.toDoubleOrNull() ?: 0.0

/** A number whose digits turn like an odometer, right to left, the way the value moved. */
@Composable
fun Digits(text: String, style: TextStyle = Type.body, modifier: Modifier = Modifier, color: Color = Color.Unspecified) {
    val measurer = rememberTextMeasurer(48)
    val ink = if (color == Color.Unspecified) style.color else color
    val plain = remember(style) { style.copy(color = Color.White, lineBreak = LineBreakSimple) }
    fun glyph(c: Char): TextLayoutResult = measurer.measure(c.toString(), plain)

    class Turn(val from: Float, val to: Float, val late: Float)
    var shown by remember { mutableStateOf(text) }
    var turns by remember { mutableStateOf(emptyMap<Int, Turn>()) } // by place, counted from the right
    val part = remember { Animatable(1f) }
    LaunchedEffect(text) {
        val before = shown
        if (before == text) return@LaunchedEffect
        val up = amount(text) >= amount(before)
        val next = HashMap<Int, Turn>()
        for (place in text.indices) {
            val c = text[text.length - 1 - place]
            val was = before.getOrNull(before.length - 1 - place)
            if (!c.isDigit() || was == null || !was.isDigit() || was == c) continue
            val to = c.digitToInt()
            val from = was.digitToInt()
            next[place] = Turn((if (up || to < from) from else from + 10).toFloat(), (if (up && to < from) to + 10 else to).toFloat(), 0.06f * min(5, next.size))
        }
        part.snapTo(if (Motion.calm || next.isEmpty()) 1f else 0f)
        turns = next
        shown = text
        part.animateTo(1f, tween(MOVE_MS, easing = EASE))
        turns = emptyMap()
    }
    val density = LocalDensity.current
    val glyphs = remember(shown, plain, density) { shown.map(::glyph) }
    val wide = glyphs.sumOf { it.size.width }
    val high = glyphs.maxOfOrNull { it.size.height } ?: 0
    val base = glyphs.maxOfOrNull { it.firstBaseline }?.roundToInt() ?: 0
    Canvas(modifier.clearAndSetSemantics { contentDescription = text }.layout { it, limits -> it.measure(limits).let { part -> layout(part.width, part.height, mapOf(FirstBaseline to base, LastBaseline to base)) { part.place(0, 0) } } }.size(with(density) { wide.toDp() }, with(density) { high.toDp() }).clipToBounds()) {
        var x = 0f
        glyphs.forEachIndexed { i, g ->
            val turn = turns[shown.length - 1 - i]
            if (turn == null) drawText(g, ink, Offset(x, 0f)) else {
                val at = turn.from + (turn.to - turn.from) * max(0f, part.value * (1 + turn.late) - turn.late)
                val low = floor(at)
                val off = (at - low) * size.height
                for ((digit, y) in listOf(low to -off, low + 1 to size.height - off)) {
                    val d = glyph('0' + (digit.toInt() % 10))
                    drawText(d, ink, Offset(x + (g.size.width - d.size.width) / 2f, y), alpha = (1 - abs(y) / size.height * 1.15f).coerceIn(0f, 1f))
                }
            }
            x += g.size.width
        }
    }
}

private val LineBreakSimple = androidx.compose.ui.text.style.LineBreak.Simple

/** A text with one rolling number in it: "{0} in 24 hours". */
@Composable
fun RowScope.Filled(text: String, style: TextStyle, color: Color, value: String) {
    for (piece in Words.pieces(Words.find(text))) if (piece is String) Say(piece, style, Modifier.alignByBaseline(), color = color, lines = 1) else Digits(value, style, Modifier.alignByBaseline(), color = color)
}

// --- Beads and tracks ------------------------------------------------------------------------------------

/** The sign of a seat on a glossy bead. */
@Composable
fun Bead(id: String, size: Dp = 28.dp, modifier: Modifier = Modifier, ring: Color? = null, wide: Dp = 1.5.dp) {
    val color = SEATS.getValue(id).color
    Box(modifier.size(size).drawWithCache {
        val r = this.size.minDimension / 2
        val light = Offset(r * 0.68f, r * 0.48f)
        val gloss = Brush.radialGradient(0f to Color.White.copy(alpha = 0.96f), 0.07f to Color.White.copy(alpha = 0.96f), 0.19f to Color.White.copy(alpha = 0.3f), 0.45f to Color.Transparent, center = light, radius = r * 2)
        val foot = Brush.radialGradient(0.78f to Color.Transparent, 1f to Color(6, 22, 32, 70), center = Offset(r, r * 0.86f), radius = r * 1.14f)
        onDrawBehind {
            drawCircle(Color(2, 12, 20, 70), r * 1.02f, Offset(r, r * 1.12f))
            ring?.let { drawCircle(it, r + wide.toPx()) }
            drawCircle(color)
            drawCircle(foot)
            drawCircle(gloss)
        }
    }, Alignment.Center) {
        val density = LocalDensity.current
        Say(signOf(id), Type.bold.size(with(density) { (size * 0.46f).toSp() }), color = Color(0xFF0F2430), modifier = Modifier.clearAndSetSemantics { })
    }
}

/** A bead that stands somewhere on its way, from 0 to 100, and glides when the number changes. In steps too small to see, so that it rests while its number hardly moves. */
@Composable
private fun Modifier.slider(at: Double, way: Brush?, marks: List<Double> = emptyList(), high: Dp): Modifier {
    val place by animateFloatAsState((at.coerceIn(0.0, 100.0) * 2).roundToInt() / 200f, tween(if (Motion.calm) 0 else MOVE_MS, easing = EASE), label = "bead")
    return drawWithCache {
        val pearl = Brush.radialGradient(0f to Color.White, 0.2f to Color.White, 0.6f to Color(245, 252, 253, 230), 1f to Color(0xFFDDF1F5), center = Offset(7.dp.toPx(), 3.dp.toPx()), radius = 15.dp.toPx())
        val shade = Brush.verticalGradient(0f to Color(2, 10, 16, 120), 0.5f to Color(2, 10, 16, 30), 1f to Color(255, 255, 255, 60))
        val w = 19.dp.toPx()
        val h = 11.dp.toPx()
        val track = high.toPx()
        onDrawBehind {
            val top = (size.height - track) / 2
            val r = CornerRadius(track / 2)
            if (way != null) drawRoundRect(way, Offset(0f, top), Size(size.width, track), r) else {
                drawRoundRect(Color(4, 16, 24, 92), Offset(0f, top), Size(size.width, track), r)
                drawRoundRect(shade, Offset(0f, top), Size(size.width, track), r, style = Stroke(1.dp.toPx()))
            }
            for (m in marks) (w / 2 + (size.width - w) * (m / 100).toFloat()).let { drawLine(Color.White.copy(alpha = 0.5f), Offset(it, top), Offset(it, top + track), 1.3.dp.toPx()) }
            // The way ends half a bead before the track does: at both ends the bead still lies on it.
            val x = 1.5.dp.toPx() + (size.width - w - 3.dp.toPx()) * place
            val y = (size.height - h) / 2
            drawRoundRect(Color(2, 12, 20, 90), Offset(x, y + 1.6.dp.toPx()), Size(w, h), CornerRadius(h / 2))
            translateTo(x, y) { drawRoundRect(pearl, size = Size(w, h), cornerRadius = CornerRadius(h / 2)) }
        }
    }
}

private inline fun androidx.compose.ui.graphics.drawscope.DrawScope.translateTo(x: Float, y: Float, draw: androidx.compose.ui.graphics.drawscope.DrawScope.() -> Unit) {
    drawContext.transform.translate(x, y)
    draw()
    drawContext.transform.translate(-x, -y)
}

@Composable
fun Track(at: Double, modifier: Modifier = Modifier, marks: List<Double> = emptyList(), label: String = "") =
    Box(modifier.height(16.dp).slider(at, null, marks, 14.dp).clearAndSetSemantics { if (label.isNotEmpty()) contentDescription = label })

private val LANE = Brush.horizontalGradient(0f to Color(255, 163, 130, 217), 0.5f to Color.White.copy(alpha = 0.3f), 1f to Color(124, 231, 195, 217))

/** From the stop to the target, and where the price is between them. */
@Composable
fun Lane(at: Double, modifier: Modifier = Modifier) = Box(modifier.fillMaxWidth().height(12.dp).slider(at, LANE, high = 5.dp).clearAndSetSemantics { })

// --- Choice and switch ------------------------------------------------------------------------------------------

/**
 * One choice out of a few; the thumb slides to the chosen one, or is dragged there. On the way each place draws the thumb
 * weakly to itself, and when it is let go it glides to the nearest.
 */
@Composable
fun <T> Choice(label: String, now: T, options: List<Pair<T, String>>, modifier: Modifier = Modifier, high: Dp = 40.dp, style: TextStyle = Type.bold, pick: (T) -> Unit) {
    val at = options.indexOfFirst { it.first == now } // -1: something else was typed or dragged
    val place = remember { Animatable(max(0, at).toFloat()) }
    var held by remember { mutableStateOf(false) }
    var near by remember { mutableStateOf(at) }
    val scope = rememberCoroutineScope()
    val choose by rememberUpdatedState(pick)
    val current by rememberUpdatedState(at)
    val choices by rememberUpdatedState(options)
    LaunchedEffect(at) { near = at; if (!held && at >= 0) place.animateTo(at.toFloat(), tween(if (Motion.calm) 0 else MOVE_MS, easing = EASE)) }
    val seen by animateFloatAsState(if (at < 0 && !held) 0f else 1f, tween(200), label = "thumb")
    val grip by animateFloatAsState(if (held) 1f else 0f, tween(200), label = "grip")
    Box(
        modifier.height(high).sunken(60.dp).semantics { contentDescription = label }.pointerInput(options.size) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                val wide = (size.width - 8.dp.toPx()) / choices.size
                fun under(x: Float) = ((x - 4.dp.toPx()) / wide - 0.5f).coerceIn(0f, choices.size - 1f)
                val start = awaitHorizontalTouchSlopOrCancellation(down.id) { change, _ -> change.consume() } ?: return@awaitEachGesture
                held = true
                fun follow(x: Float) {
                    val free = under(x)
                    val nearest = free.roundToInt()
                    val off = free - nearest
                    near = nearest
                    scope.launch { place.snapTo(nearest + off.sign * 0.5f * abs(2 * off).pow(1.6f)) }
                }
                follow(start.position.x)
                horizontalDrag(start.id) { it.consume(); follow(it.position.x) }
                held = false
                val goal = near
                scope.launch { place.animateTo(goal.toFloat(), tween(MOVE_MS, easing = EASE)) }
                if (goal != current) choose(choices[goal].first)
            }
        }.padding(4.dp),
    ) {
        Box(Modifier.fillMaxSize().drawWithCache {
            val wide = size.width / options.size
            val r = CornerRadius(size.height / 2)
            val line = 0.9.dp.toPx()
            val edge = Brush.verticalGradient(0f to Color.White.copy(alpha = 0.6f), 0.4f to Color.White.copy(alpha = 0.22f), 1f to Color.White.copy(alpha = 0.3f))
            onDrawBehind {
                val more = grip * 2.dp.toPx()
                val from = Offset(wide * place.value - more, -more)
                val area = Size(wide + 2 * more, size.height + 2 * more)
                drawRoundRect(Color(2, 10, 16, (50 * seen).toInt()), from + Offset(0f, 2.dp.toPx()), area, r)
                drawRoundRect(Color.White.copy(alpha = (0.22f - 0.08f * grip) * seen), from, area, r)
                drawRoundRect(edge, from + Offset(line / 2, line / 2), Size(area.width - line, area.height - line), r, seen, Stroke(line))
            }
        })
        Row(Modifier.fillMaxSize()) {
            options.forEachIndexed { i, (value, name) ->
                val on = i == near
                val color by androidx.compose.animation.animateColorAsState(if (on) Color.White else MUTED, tween(200), label = "name")
                Box(Modifier.weight(1f).fillMaxHeight().semantics { selected = i == at }.tap(role = Role.RadioButton) { if (value != now) pick(value) }, Alignment.Center) { Say(name, style, color = color, lines = 1, align = TextAlign.Center) }
            }
        }
    }
}

/** A switch: tapped or dragged. */
@Composable
fun Toggle(label: String, on: Boolean, modifier: Modifier = Modifier, flip: () -> Unit) {
    val place by animateFloatAsState(if (on) 1f else 0f, tween(if (Motion.calm) 0 else MOVE_MS, easing = EASE), label = "switch")
    val act by rememberUpdatedState(flip)
    val now by rememberUpdatedState(on)
    var pulled by remember { mutableFloatStateOf(-1f) }
    Box(
        modifier.tap(label, role = Role.Switch, act = flip).semantics { contentDescription = label; stateDescription = if (on) "On" else "Off" }.size(52.dp, 32.dp).pointerInput(Unit) {
            awaitEachGesture {
                val down = awaitFirstDown(requireUnconsumed = false)
                val start = awaitHorizontalTouchSlopOrCancellation(down.id) { change, _ -> change.consume() } ?: return@awaitEachGesture
                fun at(x: Float) = ((x - 17.dp.toPx()) / 18.dp.toPx()).coerceIn(0f, 1f)
                pulled = at(start.position.x)
                horizontalDrag(start.id) { it.consume(); pulled = at(it.position.x) }
                val wanted = pulled > 0.5f
                pulled = -1f
                if (wanted != now) act()
            }
        }.drawBehind {
            val at = if (pulled >= 0) pulled else place
            val r = CornerRadius(size.height / 2)
            drawRoundRect(Color(4, 16, 24, 110), cornerRadius = r)
            drawRoundRect(Color(0xFF5FCFB0).copy(alpha = at), cornerRadius = r)
            val inset = 3.dp.toPx()
            drawRoundRect(Color(0xFFF6FBFC), Offset(inset + 18.dp.toPx() * at, inset), Size(28.dp.toPx(), size.height - 2 * inset), CornerRadius(size.height / 2 - inset))
        },
    )
}

// --- Equity over time -----------------------------------------------------------------------------------------------

/** The equity of a seat as a line and the area below it. */
@Composable
fun EquityLine(row: SeatView, modifier: Modifier, fill: Float, line: Dp?) {
    val color = SEATS.getValue(row.id).color
    val points = remember(row.curve, row.equity) { (row.curve + row.equity).let { if (it.size < 2) listOf(START) + it else it } }
    Canvas(modifier) {
        val lo = points.min()
        val hi = max(points.max(), lo + 40)
        val path = Path()
        points.forEachIndexed { i, v ->
            val x = size.width * i / (points.size - 1)
            val y = size.height * (0.56f - ((v - lo) / (hi - lo)).toFloat() * 0.5f)
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        line?.let { drawPath(path, color, style = Stroke(it.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round)) }
        path.lineTo(size.width, size.height)
        path.lineTo(0f, size.height)
        path.close()
        drawPath(path, color.copy(alpha = fill))
    }
}

/** Fades out where more is waiting below. */
fun Modifier.fading(edge: Dp = 26.dp) = graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithCache {
    val from = 1 - edge.toPx() / size.height.coerceAtLeast(1f)
    val brush = Brush.verticalGradient(0f to Color.Black, from.coerceIn(0f, 1f) to Color.Black, 1f to Color.Transparent)
    onDrawWithContent { drawContent(); drawRect(brush, blendMode = BlendMode.DstIn) }
}

/** Lets a column be pushed up, and fades out at the end where more is waiting. */
@Composable
fun Modifier.upward(push: ScrollState = rememberScrollState(), edge: Dp = 26.dp): Modifier {
    return graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {
        drawContent()
        val high = edge.toPx()
        val above = (push.value / high).coerceIn(0f, 1f)
        val below = ((push.maxValue - push.value) / high).coerceIn(0f, 1f)
        if (above > 0) drawRect(Brush.verticalGradient(0f to Color.Black.copy(alpha = 1 - above), 1f to Color.Black, endY = high), size = Size(size.width, high), blendMode = BlendMode.DstIn)
        if (below > 0) drawRect(Brush.verticalGradient(0f to Color.Black, 1f to Color.Black.copy(alpha = 1 - below), startY = size.height - high, endY = size.height), Offset(0f, size.height - high), Size(size.width, high), blendMode = BlendMode.DstIn)
    }.verticalScroll(push)
}

/** A column of panes that can be pushed up. Their glass ends where the column ends. */
@Composable
fun Scroller(gap: Dp, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    var port by remember { mutableStateOf<Rect?>(null) }
    CompositionLocalProvider(LocalPort provides { port }) { Column(modifier.whereabouts { port = it }.upward(), Arrangement.spacedBy(gap), content = content) }
}

/** Lets a row be pushed sideways, and fades out at the side where more is waiting. */
@Composable
fun Modifier.sideways(edge: Dp = 28.dp): Modifier {
    val push = rememberScrollState()
    return graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }.drawWithContent {
        drawContent()
        val wide = edge.toPx()
        val left = (push.value / wide).coerceIn(0f, 1f)
        val right = ((push.maxValue - push.value) / wide).coerceIn(0f, 1f)
        if (left > 0) drawRect(Brush.horizontalGradient(0f to Color.Black.copy(alpha = 1 - left), 1f to Color.Black, endX = wide), size = Size(wide, size.height), blendMode = BlendMode.DstIn)
        if (right > 0) drawRect(Brush.horizontalGradient(0f to Color.Black, 1f to Color.Black.copy(alpha = 1 - right), startX = size.width - wide, endX = size.width), Offset(size.width - wide, 0f), Size(wide, size.height), blendMode = BlendMode.DstIn)
    }.horizontalScroll(push)
}

/** The words on the picture are drawn straight onto the canvas, in the font of the app. */
class Pencil(typeface: android.graphics.Typeface?, private val density: Float, private val height: Float) {
    private fun paint(weight: Int) = Paint(Paint.ANTI_ALIAS_FLAG or Paint.SUBPIXEL_TEXT_FLAG).apply {
        this.typeface = typeface
        textSize = height * density
        fontFeatureSettings = "tnum"
        fontVariationSettings = "'wght' $weight"
    }
    val plain = paint(500)
    val bold = paint(600)
    val back = Paint(Paint.ANTI_ALIAS_FLAG)
    private val known = HashMap<String, Float>()

    fun width(text: String, isBold: Boolean): Float {
        if (known.size > 600) known.clear()
        return known.getOrPut((if (isBold) "b" else "p") + text) { ceil((if (isBold) bold else plain).measureText(text) / density) }
    }

    fun draw(canvas: android.graphics.Canvas, label: Label, high: Float) {
        val paint = if (label.bold) bold else plain
        val alpha = label.alpha.coerceIn(0f, 1f)
        if (label.pill > 0) {
            back.color = android.graphics.Color.argb((alpha * 184).toInt(), 8, 28, 40)
            val r = high / 2 * density
            canvas.drawRoundRect(label.x * density, (label.y - high / 2) * density, (label.x + label.pill) * density, (label.y + high / 2) * density, r, r, back)
        }
        paint.color = android.graphics.Color.argb((alpha * 255).toInt(), (label.color[0] * 255).toInt(), (label.color[1] * 255).toInt(), (label.color[2] * 255).toInt())
        canvas.drawText(label.text, (label.x + if (label.pill > 0) 9 else 0) * density, label.y * density - (paint.ascent() + paint.descent()) / 2, paint)
    }
}

/** Keeps a text in one place and lets what is new fade over the old. When it is longer or shorter, what stands below moves there smoothly. */
@Composable
fun <T> Swap(key: T, modifier: Modifier = Modifier, content: @Composable (T) -> Unit) = androidx.compose.animation.AnimatedContent(
    key, modifier,
    transitionSpec = { androidx.compose.animation.ContentTransform(androidx.compose.animation.fadeIn(tween(280)) + androidx.compose.animation.slideInVertically(tween(MOVE_MS, easing = EASE)) { 24 }, androidx.compose.animation.fadeOut(tween(120)), sizeTransform = androidx.compose.animation.SizeTransform(clip = false) { _, _ -> tween(if (Motion.calm) 0 else 320, easing = EASE) }) },
    label = "swap",
) { content(it) }

/** Space that takes no part in a text for screen readers. */
@Composable
fun Dot(color: Color, size: Dp = 8.dp) = Box(Modifier.size(size).clip(CircleShape).background(color))
