package com.tradebot0.nativeapp.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.VisibilityThreshold
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineBreak
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.R
import kotlin.math.roundToInt

/* TradeBot0's glass, type and motion. */

val UP = Color(0xFF7CE7C3)
val DOWN = Color(0xFFFFAB8C)
val TEXT = Color(0xFFF4F9FA)
val MUTED = Color(236, 245, 248, 219)
val ACCENT = Color(0xFF8FE6D0)
val INK = Color(0xFF0B2430)
val WELL = Color(4, 16, 24, 72)
val WARN = Color(0xFFFFC2AB)
val CAREFUL = Color(0xFFFFB79C) // on a button that costs something

/** Green for a gain, red for a loss, and neither for nothing. */
fun tone(v: Double, none: Color = TEXT) = if (v > 0.004) UP else if (v < -0.004) DOWN else none

/** What the panes are made of: width of the round rim, thickness and frost, then the colour of the glass. */
object Panes {
    val rail = Glass(24f, 40f, 3f, "#0C1D2850")
    val pill = Glass(22f, 38f, 4f, "#0C1D2855")
    val seat = Glass(22f, 38f, 6f, "#0C1D284B")
    val you = Glass(22f, 38f, 6f, "#1A344455")
    val panel = Glass(26f, 50f, 8f, "#0C1D286F")
    val order = Glass(30f, 54f, 9f, "#0C1D2874")
    val reader = Glass(28f, 56f, 13f, "#0C1D2878")
    val plate = Glass(32f, 60f, 5f, "#0C1D2852")
    val controls = Glass(20f, 32f, 2f, "#0C1D2847")
    val now = Glass(15f, 26f, 1.2f, "#FFFFFF8A")
    val sheet = Glass(30f, 56f, 14f, "#0A1E2A9E")
    val first = Glass(30f, 56f, 10f, "#0C22306B")
}

// --- Type -----------------------------------------------------------------------------------

private val WEIGHTS = listOf(400, 500, 540, 560, 600, 650, 700)
@OptIn(ExperimentalTextApi::class)
val SANS = FontFamily(WEIGHTS.map { Font(R.font.instrument_sans, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it))) })

private fun type(size: Double, line: Double, weight: Int = 400, spacing: Double = 0.0) = TextStyle(
    color = TEXT, fontFamily = SANS, fontSize = size.sp, lineHeight = line.sp, fontWeight = FontWeight(weight), letterSpacing = spacing.em, fontFeatureSettings = "tnum", lineBreak = LineBreak.Paragraph,
)

object Type {
    val price = type(50.0, 54.0, 500, -0.045)
    val title = type(30.0, 36.0, 540, -0.025)
    val h1 = type(20.0, 26.0, 600)
    val h2 = type(17.0, 23.0, 600)
    val h3 = type(15.0, 20.0, 600)
    val body = type(14.5, 21.0)
    val bold = type(14.5, 21.0, 600)
    val small = type(12.5, 17.0)
    val smallBold = type(12.5, 17.0, 600)
    val equity = type(20.0, 25.0, 560, -0.02)
    val nav = type(11.0, 13.0, 560)
    val article = type(17.0, 27.0)
}

fun TextStyle.size(size: TextUnit, line: TextUnit = size * 1.25f) = copy(fontSize = size, lineHeight = line)

/** Words in the font of the app. lines: no more than these. room: at least these, for a text that changes by itself. */
@Composable
fun Say(
    text: String, style: TextStyle = Type.body, modifier: Modifier = Modifier, color: Color = Color.Unspecified, align: TextAlign = TextAlign.Unspecified, lines: Int = Int.MAX_VALUE, room: Int = 1,
) = BasicText(text, modifier, style.merge(TextStyle(color = color, textAlign = align)), maxLines = lines, minLines = room, overflow = TextOverflow.Ellipsis)

/** One text out of a few that are known. It takes the room of the longest of them, so nothing moves when another one comes. */
@Composable
fun OneOf(now: String, all: List<String>, style: TextStyle = Type.body, modifier: Modifier = Modifier, color: Color = Color.Unspecified) = Layout({
    Swap(now) { Say(it, style, color = color) }
    for (text in all) Say(text, style, Modifier.clearAndSetSemantics { })
}, modifier) { parts, limits ->
    val sizes = parts.map { it.measure(limits.copy(minWidth = 0, minHeight = 0)) }
    layout(if (limits.hasBoundedWidth) limits.maxWidth else sizes.maxOf { it.width }, sizes.maxOf { it.height }) { sizes.first().place(0, 0) } // the others are only measured
}

/** What something is, and at the other end of the line how much. */
@Composable
fun Line(name: String, value: String, modifier: Modifier = Modifier, style: TextStyle = Type.body, strong: TextStyle = Type.bold, color: Color = TEXT, muted: Color = MUTED) = Row(modifier.fillMaxWidth(), Arrangement.spacedBy(12.dp)) {
    Say(name, style, Modifier.weight(1f).alignByBaseline(), color = muted)
    Say(value, strong, Modifier.alignByBaseline(), color = color, lines = 1)
}

// --- Glass --------------------------------------------------------------------------------------

/** A pane of glass lies on the picture, and the picture draws the glass. This says where and of what. */
@Stable
class Pane {
    var box by mutableStateOf<Rect?>(null)
    var glass by mutableStateOf(Panes.seat)
    var radius by mutableStateOf(0f)
    var share: () -> Float = { 1f }

    /** What the pane grows out of or shrinks into, and how far it is its own shape: 1 is all of it. */
    var from: Rect? = null
    var part: () -> Float = { 1f }

    /** What can be seen of the column in which the pane is pushed up and down. */
    var port: () -> Rect? = { null }
}

val LocalPanes = staticCompositionLocalOf { mutableStateListOf<Pane>() }

/** How much of what is shown here can be seen, for the glass, which the picture draws. */
val LocalShare = staticCompositionLocalOf<() -> Float> { { 1f } }

/** See Pane.port. */
val LocalPort = staticCompositionLocalOf<() -> Rect?> { { null } }

/** Whatever changes its height because a text in it needs another line does so smoothly, and takes what stands around it along. */
@Composable
fun Modifier.grows(): Modifier = if (Motion.calm) this else animateContentSize(spring(stiffness = 420f, visibilityThreshold = IntSize.VisibilityThreshold))

/** Puts this on a pane of glass. The glass grows with what lies on it, never all at once. */
@Composable
fun Modifier.pane(glass: Glass, radius: Dp, from: Rect? = null, part: () -> Float = { 1f }): Modifier {
    val panes = LocalPanes.current
    val pane = remember { Pane() }
    val scale = LocalDensity.current.density
    pane.glass = glass
    pane.radius = radius.value
    pane.share = LocalShare.current
    pane.from = from
    pane.port = LocalPort.current
    pane.part = part
    DisposableEffect(pane) {
        panes.add(pane)
        onDispose { panes.remove(pane) }
    }
    return onGloballyPositioned {
        val at = it.localToRoot(Offset.Zero)
        val end = it.localToRoot(Offset(it.size.width.toFloat(), it.size.height.toFloat()))
        pane.box = Rect(at.x / scale, at.y / scale, end.x / scale, end.y / scale)
    }.grows()
}

/** The panes as the picture wants them. */
fun collect(panes: List<Pane>): FloatArray {
    val out = ArrayList<Float>(panes.size * 13)
    for (p in panes) {
        val own = p.box?.let { box -> p.port()?.let { Rect(box.left, maxOf(box.top, it.top), box.right, minOf(box.bottom, it.bottom)) } ?: box } ?: continue
        // Of a pane that is pushed out of its column not even a hair stays at the edge.
        val share = p.share() * if (own.height < p.box!!.height - 1) ((own.height - 8) / 26).coerceIn(0f, 1f) else 1f
        if (share <= 0.004f || own.width <= 0f || own.height < 1f) continue
        val from = p.from
        val part = p.part()
        val box = if (from == null || part >= 1f) own else Rect(from.left + (own.left - from.left) * part, from.top + (own.top - from.top) * part, from.right + (own.right - from.right) * part, from.bottom + (own.bottom - from.bottom) * part)
        out += listOf(box.left, box.top, box.width, box.height)
        out += p.glass.tint.toList()
        out += listOf(minOf(p.radius, box.width / 2, box.height / 2), p.glass.rim, p.glass.thick, p.glass.frost, share)
    }
    return out.toFloatArray()
}

// --- Coming and going ---------------------------------------------------------------------------------

/** Fades its content in and out, glass included. What has faded out is gone. */
@Composable
fun Layer(shown: Boolean, modifier: Modifier = Modifier, content: @Composable BoxScope.() -> Unit) {
    val alpha = remember { Animatable(0f) }
    LaunchedEffect(shown) { alpha.animateTo(if (shown) 1f else 0f, tween(if (Motion.calm) 0 else if (shown) 280 else LEAVE_MS)) }
    val there by remember { derivedStateOf { alpha.value > 0f } }
    if (!shown && !there) return
    val outer = LocalShare.current
    CompositionLocalProvider(LocalShare provides remember(outer) { { outer() * alpha.value } }) {
        Box(modifier.graphicsLayer { this.alpha = alpha.value }.then(if (shown) Modifier else Modifier.untouched()), content = content)
    }
}

/** Takes all touches, so that nothing below hears them. */
fun Modifier.untouched() = pointerInput(Unit) { awaitPointerEventScope { while (true) awaitPointerEvent().changes.forEach { it.consume() } } }

/** While out, this part stands so far from its place, over the nearest side of the screen. */
@Composable
fun Modifier.away(out: Boolean, x: Dp = 0.dp, y: Dp = 0.dp, wait: Int = 0, ms: Int = 640): Modifier {
    val part = remember { Animatable(if (out) 1f else 0f) }
    LaunchedEffect(out) { part.animateTo(if (out) 1f else 0f, tween(if (Motion.calm) 0 else ms, wait, EASE)) }
    return offset { IntOffset((x.toPx() * part.value).roundToInt(), (y.toPx() * part.value).roundToInt()) }
}

// --- Pressing --------------------------------------------------------------------------------------------

/** Can be pressed, and gives way a little while it is. */
@Composable
fun Modifier.tap(label: String? = null, enabled: Boolean = true, role: Role = Role.Button, source: MutableInteractionSource = remember { MutableInteractionSource() }, act: () -> Unit): Modifier {
    val pressed by source.collectIsPressedAsState()
    val size by animateFloatAsState(if (pressed && enabled) 0.965f else 1f, tween(160), label = "press")
    return graphicsLayer { scaleX = size; scaleY = size; alpha = if (enabled) 1f else 0.45f }.clickable(source, null, enabled, label, role, act)
}

/** The edge of small glass: a hair all around, brighter where the light falls on it. */
fun Modifier.lit(radius: Dp, strong: Float = 1f) = drawWithCache {
    val line = 0.9.dp.toPx()
    val brush = Brush.verticalGradient(0f to Color.White.copy(alpha = 0.42f * strong), 0.35f to Color.White.copy(alpha = 0.14f * strong), 0.7f to Color.White.copy(alpha = 0.12f * strong), 1f to Color.White.copy(alpha = 0.22f * strong))
    val r = minOf(radius.toPx(), size.minDimension / 2) - line / 2
    onDrawWithContent {
        drawContent()
        drawRoundRect(brush, Offset(line / 2, line / 2), Size(size.width - line, size.height - line), CornerRadius(r), style = Stroke(line))
    }
}

/** A sunken place for something that slides or is typed. */
fun Modifier.sunken(radius: Dp, color: Color = Color(4, 16, 24, 84)) = drawWithCache {
    val r = CornerRadius(minOf(radius.toPx(), size.minDimension / 2))
    val line = 1.4.dp.toPx()
    val shade = Brush.verticalGradient(0f to Color(2, 10, 16, 120), 0.4f to Color(2, 10, 16, 20), 1f to Color(255, 255, 255, 34))
    onDrawBehind {
        drawRoundRect(color, cornerRadius = r)
        drawRoundRect(shade, Offset(line / 2, line / 2), Size(size.width - line, size.height - line), CornerRadius(r.x - line / 2), style = Stroke(line))
    }
}
