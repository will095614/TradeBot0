package com.tradebot0.nativeapp.ui

import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.calculateEndPadding
import androidx.compose.foundation.layout.calculateStartPadding
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.tradebot0.nativeapp.R
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.intelligence.StoryView
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.exp
import kotlin.math.max

/** Where everything has its place in this window, in dp from its top left corner. */
internal class Places(val fit: Fit, val top: Dp, val bottom: Dp, val start: Dp, val end: Dp, headHigh: Dp, orderHigh: Dp) {
    val w = fit.w
    val h = fit.h
    private val side = if (fit.low) 8.dp else if (fit.wide) 14.dp else if (fit.hand) 10.dp else 12.dp
    val gap = if (fit.hand) 7.dp else 8.dp
    val left = start + side
    val right = w - end - side
    val headTop = top + if (fit.low) 8.dp else if (fit.tight) 2.dp else 6.dp
    val foot = h - maxOf(bottom + if (fit.low) 2.dp else 6.dp, 8.dp) // nothing stands below it

    // The way to everything: at the bottom, or at the left side of a wide screen.
    val navHigh = if (fit.squat) 50.dp else if (fit.tight) 52.dp else if (fit.hand) 56.dp else 60.dp
    val navTop = foot - navHigh
    val railWide = if (fit.low) 62.dp else 72.dp

    // What stands beside the chart of a wide screen
    val columnWide = if (fit.large) 380.dp else if (fit.low) (w * 0.36f).coerceIn(236.dp, 320.dp) else if (w > 780.dp) 350.dp else 316.dp
    val columnLeft = right - columnWide

    // The seats: yours, and the bots below the chart. A phone on its side has them all in the column.
    val youHigh = if (fit.squat) 78.dp else if (fit.tight || fit.low) 84.dp else if (fit.hand) 90.dp else 96.dp
    val youTop = if (fit.low) headTop else if (fit.wide) headTop + 60.dp else navTop - gap - youHigh
    val stripHigh = if (fit.low || fit.squat) 0.dp else if (fit.hand) (if (fit.tight) 76.dp else 82.dp) else if (h < 840.dp) 112.dp else 120.dp
    val stripTop = if (fit.wide) foot - stripHigh else youTop - gap - stripHigh

    // The chart and the bar below it. It begins right of the rail on wide screens.
    val chartLeft = if (fit.wide) left + railWide + (if (fit.low) 8.dp else 12.dp) else left
    val chartRight = if (fit.wide) columnLeft - gap else right
    val controlsHigh = if (fit.tight || fit.low) 44.dp else if (fit.hand) 46.dp else 50.dp
    val controls = !fit.squat || h >= 430.dp // half a screen may be too low even for them
    private val seats = if (fit.squat) youTop else stripTop
    val controlsTop = if (fit.low) foot - controlsHigh else if (controls) seats - gap - controlsHigh else seats
    val headBottom = headTop + headHigh

    // The order. The chart above it, or beside it, stays large enough to drag its levels.
    val orderWide = if (fit.low) (w * 0.54f).coerceIn(340.dp, 460.dp) else if (fit.wide) minOf(400.dp, w * 0.46f) else minOf(w - 16.dp, 520.dp)
    val orderLeft = if (fit.wide) w - end - orderWide - 8.dp else (w - orderWide) / 2
    val orderTop = if (fit.wide) headTop + (foot - headTop - orderHigh) / 2 else foot - orderHigh
    val orderMost = foot - headTop - if (fit.wide || fit.squat) 0.dp else if (fit.tight) 235.dp else 270.dp
    val orderControls = fit.wide || !fit.tight && !fit.squat
    val orderControlsTop = if (fit.wide) foot - controlsHigh else orderTop - 8.dp - controlsHigh

    // Find and the settings, next to the navigation, which stays.
    val pageFoot = if (fit.wide) foot else navTop - gap
    private val pageRoom = if (fit.wide) right - chartLeft else w - 20.dp
    fun pageWide(most: Dp) = minOf(pageRoom, most)
    fun pageLeft(most: Dp) = (if (fit.wide) chartLeft else 10.dp) + (pageRoom - pageWide(most)) / 2

    /** Beside an order the chart has the place of the rail, too. */
    fun partsLeft(order: Boolean) = if (fit.low && order) left else chartLeft

    /** Half a screen shows the order alone. */
    fun hidden(order: Boolean) = fit.squat && order

    /** Where the candles go in this scene. */
    fun room(stage: Stage) = room(stage.ordering, stage.scene == Scene.ALONE || stage.joining, stage.scene == Scene.NONE)

    /** order: next to an order. alone: nothing but the chart. all: with all parts of the arena. */
    fun room(order: Boolean, alone: Boolean, all: Boolean): Room {
        val edge = if (order && fit.wide) orderLeft - 4.dp else if (alone || !fit.wide) right + 4.dp else columnLeft - 6.dp
        val low = if (alone) h - bottom - 70.dp else if (order) (if (orderControls) orderControlsTop else orderTop) - 24.dp else controlsTop - 24.dp
        val tools = if (!fit.wide && !fit.hand && all) 56 else 6 // next to the bar with the tools
        return Room(w.value, h.value, partsLeft(order).value + tools, edge.value - if (fit.hand) 84 else 98, headBottom.value + 27, max(headBottom.value + 60, low.value - 14), low.value + 4, close = if (order) 1.15f else 1f, scale = if (fit.hand) 47f else 53f)
    }
}

/** How high the sun is, how dark the look, where it stands across the screen, how much of this sky covers the chart, and how far its light reaches over the water, candle by candle. */
private class Dawn(private val stage: Stage) {
    private var now = floatArrayOf(0.22f, 0f, 0.8f, if (stage.page == Page.ARENA) 0f else 1f, 0f)
    private var goal: List<Float>? = null
    private var was = stage.page
    private var halt: () -> Unit = {}
    val share: Float get() = now[3]

    fun move(across: Float) {
        val inside = stage.page == Page.ARENA
        val way = inside || stage.page == Page.START
        val up = when (stage.page) { Page.LANGUAGE -> 0.3f; Page.KEY -> 0.48f; Page.LOOK -> 0.72f; else -> 0.22f + stage.progress * 0.0078f }
        val to = listOf(up, stage.night, if (way) across else 0.72f, if (inside) 0f else 1f, if (way) stage.progress / 100f else 1f)
        if (to == goal || inside && share == 0f) return
        if (goal == null) now[1] = to[1]
        goal = to
        halt()
        val from = now
        val stepped = was != stage.page && !way // from one step of the first start to the next the sun takes its time
        was = stage.page
        halt = Motion.tween(if (inside) 900 else if (stepped) 1250 else MOVE_MS, 0, if (stepped) swing else curve) { k -> now = FloatArray(5) { from[it] + (to[it] - from[it]) * k } }
    }

    fun paint(pen: Pen) {
        sunrise(pen, Sunrise(pen.h * 0.52f, pen.w * now[2], max(28f, pen.h * 0.042f), pen.h * 0.2f), now[0], now[1], now[3], now[4])
        // Light leaves the button that was pressed, and a wave runs out from it over sky and sea.
        val ring = stage.ring ?: return
        val age = ((Motion.shown() - ring.began) / 1000).toFloat().coerceAtLeast(0f)
        if (age > RING_SEC) return
        val fade = exp(-age * 2.9f) * (1 - age / RING_SEC)
        val far = 1000 * (1 - exp(-age * 1.7f))
        val light = blend("#FFE2B4", "#CFE0FF", now[1])
        pen.wave(ring.x, ring.y, far, 20 * fade)
        pen.above()
        pen.light(ring.x, ring.y, 150 + far * 0.7f, 34 + far * 0.34f, light, 0.55f * fade)
    }

    private companion object { const val RING_SEC = 2f }
}

@Composable
fun Screen(stage: Stage) {
    val density = LocalDensity.current
    // The arena has a fixed place for everything, so letters grow only a little there; what is read grows as far as the user wants (see Reading).
    CompositionLocalProvider(LocalDensity provides Density(density.density, density.fontScale.coerceIn(0.85f, 1.12f))) {
        BoxWithConstraints(Modifier.fillMaxSize()) {
            val fit = Fit(maxWidth, maxHeight)
            val direction = LocalLayoutDirection.current
            val bars = WindowInsets.systemBars.union(WindowInsets.displayCutout).asPaddingValues()
            var headHigh by remember { mutableStateOf(106.dp) }
            var orderHigh by remember { mutableStateOf(520.dp) }
            Immersed(fit.low)
            val canvas = LocalView.current
            val fast = stage.fast
            if (Build.VERSION.SDK_INT >= 35) SideEffect { canvas.requestedFrameRate = fast } // together with setFrameRatePowerSavingsBalanced(false) this would do nothing
            val places = Places(fit, bars.calculateTopPadding(), bars.calculateBottomPadding(), bars.calculateStartPadding(direction), bars.calculateEndPadding(direction), headHigh, orderHigh)
            val panes = remember { mutableStateListOf<Pane>() }
            val magnifier = remember { Magnifier() }
            CompositionLocalProvider(LocalPanes provides panes, LocalMagnifier provides magnifier) {
                Picture(stage, places, panes)
                val d = stage.arena
                if (d != null && stage.page == Page.ARENA) Arena(stage, d, places, { headHigh = it }) { orderHigh = it }
                Welcome(stage, fit, bars)
                Magnified(magnifier)
            }
            BackHandler { stage.goBack() }
            Keyboard()
        }
    }
}

/** While the keyboard is there, back only puts it away. Most phones do so themselves, but not all of them every time. */
@Composable
private fun Keyboard() {
    val ime = WindowInsets.ime
    val density = LocalDensity.current
    val there by remember(density) { derivedStateOf { ime.getBottom(density) > 0 } }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    if (there) BackHandler { keyboard?.hide(); focus.clearFocus() }
}

/** A phone on its side is so low that the status bar makes way. It comes back for a moment with a swipe from the top. */
@Composable
private fun Immersed(low: Boolean) {
    val window = LocalActivity.current?.window ?: return
    LaunchedEffect(window, low) {
        val bars = WindowCompat.getInsetsController(window, window.decorView)
        bars.systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        if (low) bars.hide(WindowInsetsCompat.Type.statusBars()) else bars.show(WindowInsetsCompat.Type.statusBars())
    }
}

/** Lets what is written here grow as large as the user has set it in Android. */
@Composable
private fun Reading(content: @Composable () -> Unit) {
    val density = LocalDensity.current
    CompositionLocalProvider(LocalDensity provides Density(density.density, LocalConfiguration.current.fontScale.coerceIn(0.85f, 1.7f)), content)
}

/** The picture behind everything, and the words that belong to it. */
@Composable
private fun Picture(stage: Stage, places: Places, panes: List<Pane>) {
    val context = LocalContext.current
    val scale = LocalDensity.current.density
    val pencil = remember(scale) { Pencil(ResourcesCompat.getFont(context, R.font.instrument_sans), scale, 12f) }
    val view = remember { PictureView(context) }
    val dawn = remember { Dawn(stage) }
    remember(pencil) { stage.chart = Chart(pencil::width); stage.chart }
    val chart = stage.chart
    val room = places.room(stage)
    val input = if (stage.page == Page.ARENA || stage.page == Page.START) stage.chartInput()?.let { if (places.hidden(stage.ordering)) it.copy(quiet = true, edit = null) else it } else null
    val language = Words.language
    stage.progress
    stage.night // whoever reads it is drawn anew when another background is chosen, also before the chart is there
    val fast = stage.fast
    SideEffect {
        view.density = scale
        view.fast = fast
        chart.resize(room)
        input?.let { chart.show(it) }
        dawn.move((room.right + 14) / room.w)
    }
    LaunchedEffect(language, panes.size) { Motion.refresh() }
    AndroidView({ view }, Modifier.fillMaxSize())
    Canvas(Modifier.fillMaxSize().clearAndSetSemantics { }) {
        Motion.tick
        val pen = Pen(Frame(size.width / scale, size.height / scale, view.columns(size.width / scale)))
        var labels = emptyList<Label>()
        if (dawn.share < 1f) {
            labels = chart.paint(pen)
            stage.flights.clash(pen)
            stage.flights.paint(pen)
        }
        if (dawn.share > 0f) dawn.paint(pen)
        val frame = pen.finish()
        frame.panes = collect(panes)
        view.show(frame)
        drawIntoCanvas { canvas -> for (label in labels) pencil.draw(canvas.nativeCanvas, label, 22f) }
    }
}

private fun Modifier.place(x: Dp, y: Dp) = offset(x, y)

@Composable
private fun BoxScope.Arena(stage: Stage, d: ArenaState, p: Places, head: (Dp) -> Unit, order: (Dp) -> Unit) {
    val fit = p.fit
    val density = LocalDensity.current
    val scene = stage.scene
    val out = scene != Scene.NONE
    val kept = rememberSaveableStateHolder()
    val modal = remember { Animatable(0f) } // how far something has come up over the arena
    val covered = stage.over != Over.NONE && stage.over != Over.PANEL
    val panel = Over.PANEL in stage.pile // also while a card lies on it
    val orderPart = remember { Animatable(0f) } // how far the order is there
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("text/csv")) { it?.let(stage::export) }
    val export = { save.launch("tradebot0_trades_${SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())}.csv") }
    var card by remember { mutableStateOf<Rect?>(null) }
    val given = stage.morphs && (stage.ordering || scene == Scene.HOME) // the card gives its glass to the order while it is one with it
    val base = LocalShare.current
    val outside: () -> Float = { base() * (1 - modal.value * 2.5f).coerceIn(0f, 1f) }

    CompositionLocalProvider(LocalShare provides outside) {
        Box(Modifier.fillMaxSize().graphicsLayer { alpha = (1 - modal.value * 2.5f).coerceIn(0f, 1f) }.then(if (covered) Modifier.clearAndSetSemantics { } else Modifier)) {
            Layer(!stage.news && !panel, Modifier.fillMaxSize()) {
                var hover by remember { mutableStateOf<Pair<Candle, Float>?>(null) }
                Box(Modifier.fillMaxSize().semantics { contentDescription = tr("ETH/USD price chart") }.hovering(stage) { hover = it })
                val hidden = p.hidden(stage.ordering)
                val partsLeft by animateDpAsState(p.partsLeft(stage.ordering), tween(if (Motion.calm) 0 else 640, easing = EASE), label = "left")
                if (!stage.joining && !hidden) OnChart(stage, d, fit.hand)
                hover?.let { (bar, x) -> Hover(stage, bar, x, p) }
                Head(stage, d, fit, Modifier.place(partsLeft + if (fit.wide && !fit.low) 6.dp else 4.dp, p.headTop).away(stage.joining || hidden, y = -(260).dp, ms = 1000).onSizeChanged { head(with(density) { it.height.toDp() }) })
                if (!fit.hand) Tools(stage, d, if (fit.wide) Modifier.place(p.left + 10.dp, p.h - p.bottom - 150.dp).away(out, x = -(p.left + 90.dp)) else Modifier.place(p.left, p.controlsTop - 8.dp - 134.dp).away(out, x = -(90).dp))
                if (p.stripHigh > 0.dp) Strip(stage, d, p, Modifier.place(0.dp, p.stripTop).away(out, y = 520.dp))
                if (scene == Scene.ORDER && !hidden) Handles(stage)
                val controlsY = if (stage.ordering) p.orderControlsTop else p.controlsTop
                if (if (stage.ordering) p.orderControls else p.controls) {
                    val bar = Modifier.place(partsLeft, 0.dp).at(controlsY.value, fit).away(out && !stage.ordering && scene != Scene.HOME, y = 460.dp)
                    val wide = (if (stage.ordering && fit.wide) p.orderLeft - p.gap else p.chartRight) - partsLeft
                    if (fit.hand) HandControls(stage, d, wide, p.controlsHigh, bar.width(wide)) else ChartControls(stage, fit, bar.width(minOf(wide, if (fit.large) 420.dp else 372.dp)))
                }
                CompositionLocalProvider(LocalShare provides { outside() * if (given && orderPart.value > 0f) 0f else 1f }) {
                    YourCard(stage, d, p.youHigh, Modifier.place(if (fit.wide) p.columnLeft else p.left, p.youTop).width(if (fit.wide) p.columnWide else p.right - p.left).away(out && !given, x = if (fit.wide) 560.dp else 0.dp, y = if (fit.wide) 0.dp else 460.dp, wait = 30)
                        .graphicsLayer { alpha = if (given && orderPart.value > 0f) (1 - orderPart.value * 8).coerceAtLeast(0f) else 1f }) { if (scene == Scene.NONE || given) card = it }
                }
                val below = p.youTop + p.youHigh + p.gap
                if (fit.low) BotLines(stage, d, Modifier.place(p.columnLeft, below).away(out, x = 560.dp, wait = 50).width(p.columnWide).height(p.foot - below))
                else if (fit.wide) Column(Modifier.place(p.columnLeft, below).away(out, x = 560.dp, wait = 50).width(p.columnWide).height(p.stripTop - 8.dp - below), Arrangement.spacedBy(8.dp)) {
                    if (fit.large) Market(stage, d, short = p.h < 820.dp)
                    Log(stage, d, export, Modifier.weight(1f))
                }
            }
            val storiesScroll = rememberLazyListState()
            // A page that fades out stays as it was until it is gone, and is found again the way it was left.
            val inNews = stage.news && !panel
            var story by remember { mutableStateOf(stage.story) }
            if (inNews) story = stage.story
            var direction by remember { mutableStateOf(stage.news) }
            if (panel) direction = stage.news
            Layer(inNews, Modifier.fillMaxSize()) { kept.SaveableStateProvider("news") { Reading { News(stage, d, p, storiesScroll, story) } } }
            Layer(panel, Modifier.fillMaxSize()) { kept.SaveableStateProvider(if (direction) "direction" else "market") {
                val top = p.headTop + if (fit.wide && !fit.low) 60.dp else 0.dp
                val area = Modifier.place(p.chartLeft, top).width(p.right - p.chartLeft).height((if (fit.wide) p.foot else p.navTop - p.gap) - top)
                // Two panels: one above the other, or side by side on a phone on its side.
                if (fit.low) Row(area, Arrangement.spacedBy(p.gap)) {
                    val half = Modifier.weight(1f).fillMaxHeight()
                    if (direction) {
                        DirectionPanel(d, half, true)
                        Column(half, Arrangement.spacedBy(p.gap)) { Reasons(stage, d, Modifier.weight(1f)); GeminiLine(stage, d, Modifier.fillMaxWidth()) }
                    } else { Market(stage, d, half); Log(stage, d, export, half) }
                } else Column(area, Arrangement.spacedBy(8.dp)) {
                    if (direction && (fit.tight || fit.squat)) Scroller(8.dp) { DirectionPanel(d, Modifier.fillMaxWidth()); Reasons(stage, d, Modifier.height(330.dp)); GeminiLine(stage, d, Modifier.fillMaxWidth()) }
                    else if (direction) { DirectionPanel(d, Modifier.fillMaxWidth()); Reasons(stage, d, Modifier.weight(1f)); GeminiLine(stage, d, Modifier.fillMaxWidth()) }
                    else if (fit.squat) Scroller(8.dp) { Market(stage, d); Log(stage, d, export, Modifier.height(300.dp)) }
                    else { Market(stage, d, short = fit.tight); Log(stage, d, export, Modifier.weight(1f)) }
                }
            } }
            if (fit.wide && !fit.low || !stage.news && !panel) EvolutionPill(stage, d, fit, Modifier.align(Alignment.TopEnd).padding(top = p.headTop, end = p.w - if (fit.low) p.chartRight else p.right).away(out || stage.toast != null && fit.hand, x = if (fit.low) 0.dp else 460.dp, y = if (fit.low) -(120).dp else 0.dp))
        }

        // The way to everything. It stays next to Find and the settings, and leaves with the rest when something else comes up.
        val gone = covered && !stage.over.isPage
        val way by animateFloatAsState(if (gone) 0f else 1f, tween(if (Motion.calm) 0 else 220), label = "navigation")
        CompositionLocalProvider(LocalShare provides { base() * way }) {
            Box(Modifier.fillMaxSize().graphicsLayer { alpha = way }.then(if (gone) Modifier.clearAndSetSemantics { } else Modifier)) {
                Navigation(stage, fit, if (fit.low) Modifier.place(p.left, p.headTop).height(p.foot - p.headTop).away(out, x = -(p.left + 90.dp)) else if (fit.wide) Modifier.place(p.left, p.headTop).away(out, x = -(p.left + 90.dp)) else Modifier.place(p.left, p.navTop).width(p.right - p.left).height(p.navHigh).away(out, y = 460.dp, wait = 60))
            }
        }

        // The order: it grows out of the card, or comes over the edge.
        val ordering = stage.ordering
        var shown by remember { mutableStateOf<Ticket?>(null) }
        LaunchedEffect(ordering, scene) {
            if (scene == Scene.ORDER) { shown = stage.ticket; orderPart.animateTo(1f, tween(if (Motion.calm) 0 else if (stage.morphs) 760 else 1100, easing = EASE)) }
            else if (orderPart.value > 0f) { orderPart.animateTo(0f, tween(if (Motion.calm) 0 else if (stage.morphs) 520 else 640, if (scene == Scene.SENT && !Motion.calm) 220 else 0, EASE)); shown = null }
        }
        if (ordering || orderPart.value > 0f) {
            val from = if (stage.morphs) card else null
            val part = { orderPart.value }
            // The keyboard lifts the order as far as it has to, so that the number that is typed can be seen.
            val typed = remember { Typed() }
            val ime = WindowInsets.ime.asPaddingValues().calculateBottomPadding()
            val lift by animateDpAsState(if (ime > p.bottom && typed.foot > 0) (typed.foot.dp + p.orderTop + 10.dp - (p.h - ime)).coerceAtLeast(0.dp) else 0.dp, tween(if (Motion.calm) 0 else 200), label = "lift")
            // It stands on its foot (on a wide screen around its middle) and grows from there, together with its glass.
            Box(Modifier.offset(x = p.orderLeft).layout { it, limits -> it.measure(limits.copy(minHeight = 0)).let { panel -> layout(panel.width, panel.height) { panel.place(0, (if (fit.wide) (p.headTop + p.foot).roundToPx() / 2 - panel.height / 2 else p.foot.roundToPx() - panel.height) - lift.roundToPx()) } } }.width(p.orderWide)
                .offset { if (from != null) IntOffset.Zero else ((1 - orderPart.value) * (if (fit.wide) p.orderWide + 40.dp else p.h - p.orderTop + 40.dp).toPx()).toInt().let { if (fit.wide) IntOffset(it, 0) else IntOffset(0, it) } }
                .pane(Panes.order, 34.dp, from, part).then(if (scene == Scene.ORDER) Modifier.pointerInput(Unit) { detectTapGestures { } } else Modifier)
                .graphicsLayer { alpha = if (from == null) 1f else (orderPart.value * 4 - 3).coerceIn(0f, 1f) }.onSizeChanged { if (it.height > 0) order(with(density) { it.height.toDp() }) }) {
                CompositionLocalProvider(LocalTyped provides typed) { OrderPanel(stage, d, p.orderMost, dense = fit.low, hand = fit.hand && !fit.low, tiny = fit.low && p.orderWide < 420.dp) }
            }
        }
        if (stage.joining || stage.first || stage.won) Joining(stage, d, p)
        Skip(stage)
        if (scene == Scene.ALONE) Eye(stage, p)
    }

    Modals(stage, d, p, modal, covered)
    Toasts(stage, p)
}

/** The way back from the chart alone. It fades while nobody touches the screen. */
@Composable
private fun Eye(stage: Stage, p: Places) {
    var touched by remember { mutableStateOf(0) }
    var awake by remember { mutableStateOf(true) }
    LaunchedEffect(touched) { awake = true; delay(2500); awake = false }
    Box(Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { touched++ } }) {
        Layer(awake, Modifier.align(Alignment.BottomCenter).padding(bottom = p.bottom + 12.dp)) { Box(Modifier.pane(Panes.controls, 27.dp)) { Round("eye", tr("Show everything"), size = 54.dp, filled = false) { stage.alone() } } }
    }
}

/** While something plays by itself, a tap takes the short way. */
@Composable
private fun Skip(stage: Stage) { if (stage.staged) Box(Modifier.fillMaxSize().pointerInput(Unit) { detectTapGestures { stage.skip() } }) }

@Composable
private fun Strip(stage: Stage, d: ArenaState, p: Places, modifier: Modifier) {
    val rows = d.bots.sortedByDescending { it.equity }
    if (p.fit.hand) {
        val each = (p.right - p.left - 5.dp * 4) / 5
        LazyRow(modifier.fillMaxWidth().height(p.stripHigh), contentPadding = PaddingValues(start = p.left, end = p.w - p.right), horizontalArrangement = Arrangement.spacedBy(5.dp), userScrollEnabled = false) {
            items(rows, { it.id }) { r -> BotTile(stage, d, r, Modifier.animateItem().width(each).height(p.stripHigh)) }
        }
    } else if (p.fit.large) Row(modifier.padding(start = p.chartLeft, end = p.w - p.right).fillMaxWidth().height(p.stripHigh), Arrangement.spacedBy(8.dp)) { for (r in rows) key(r.id) { BotCard(stage, d, r, Modifier.weight(1f).height(p.stripHigh), curve = p.stripHigh - 95.dp) } }
    else LazyRow(modifier.fillMaxWidth().height(p.stripHigh), contentPadding = PaddingValues(start = if (p.fit.wide) p.chartLeft else p.left, end = p.w - p.right), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        items(rows, { it.id }) { r -> BotCard(stage, d, r, Modifier.animateItem().width(if (Words.inEnglish) 238.dp else 208.dp).height(p.stripHigh), curve = p.stripHigh - 95.dp) }
    }
}

// --- The candle under the finger ------------------------------------------------------------------

/** A finger that rests on the chart looks at a candle, and may move on from there. */
@Composable
private fun Modifier.hovering(stage: Stage, tell: (Pair<Candle, Float>?) -> Unit) = pointerInput(Unit) {
    awaitEachGesture {
        val down = awaitFirstDown()
        if (stage.scene != Scene.NONE && stage.scene != Scene.ORDER) { waitForUpOrCancellation(); return@awaitEachGesture }
        tell(stage.chart.barAt(down.position.x / density))
        while (true) {
            val change = awaitPointerEvent(PointerEventPass.Main).changes.firstOrNull { it.id == down.id } ?: break
            if (!change.pressed) break
            change.consume()
            tell(stage.chart.barAt(change.position.x / density))
        }
        tell(null)
    }
}

@Composable
private fun Hover(stage: Stage, bar: Candle, x: Float, p: Places) {
    val room = p.room(stage)
    Box(Modifier.place(x.dp, (room.top - 10).dp).size(1.dp, (room.bottom - room.top + 30).dp).background(Color.White.copy(alpha = 0.55f)))
    val wide = 268.dp
    Row(
        Modifier.place((x.dp - wide / 2).coerceIn(p.chartLeft, (p.chartRight - wide).coerceAtLeast(p.chartLeft)), (room.top - 22).dp).width(wide).clip(RoundedCornerShape(14.dp)).background(Color(8, 28, 40, 225)).padding(horizontal = 11.dp, vertical = 5.dp),
        Arrangement.SpaceBetween,
    ) {
        Say(clockOf(bar.t), Type.smallBold)
        for ((name, v) in listOf("Open#candle" to bar.o, "High" to bar.h, "Low" to bar.l, "Close#candle" to bar.c)) Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) { Say(tr(name).take(1), Type.small, color = MUTED); Say(number(v, if (v < 10000) 1 else 0), Type.small) }
    }
}

// --- News ---------------------------------------------------------------------------------------------

@Composable
private fun News(stage: Stage, d: ArenaState, p: Places, scroll: androidx.compose.foundation.lazy.LazyListState, open: String?) {
    val kept = rememberSaveableStateHolder()
    val fit = p.fit
    val left = if (fit.wide) p.chartLeft else p.left
    val foot = if (fit.wide) p.foot else p.navTop - p.gap
    val bar = if (fit.low) 36.dp else 46.dp
    // A story that is being read stays, also when newer ones have pushed it out of the list.
    var last by remember { mutableStateOf<StoryView?>(null) }
    val story = d.stories.firstOrNull { it.id == open } ?: last?.takeIf { it.id == open }
    if (story != null) last = story
    SideEffect { stage.beside = fit.wide }
    val q = d.quote
    Row(Modifier.place(left + 6.dp, p.headTop).width((if (fit.wide && !fit.low) p.columnLeft - 10.dp else p.right) - left - 12.dp).height(bar), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Say(tr("News"), if (fit.low) Type.h1 else Type.title)
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) { Digits(number(q.price), Type.h1); Digits(percent(q.changePct), Type.bold, color = if (q.changePct >= 0) UP else WARN) }
    }
    val top = p.headTop + if (fit.low) bar + 4.dp else if (fit.wide) 60.dp else 52.dp
    Row(Modifier.place(left, top).width(p.right - left).height(foot - top), Arrangement.spacedBy(10.dp)) {
        if (fit.wide) {
            val chosen = story ?: d.stories.firstOrNull()
            Stories(stage, d, scroll, Modifier.weight(0.8f), chosen?.id, narrow = fit.low)
            Reader(stage, chosen, Modifier.weight(if (fit.large) 1.1f else 1.2f), fit.low)
            if (fit.large && p.w > 1100.dp) Scroller(10.dp, Modifier.width(320.dp)) { DirectionPanel(d, Modifier.fillMaxWidth()); GeminiPanel(stage, d, Modifier.fillMaxWidth()); Reasons(stage, d, Modifier.height(320.dp)) }
        } else Box(Modifier.fillMaxSize()) {
            Layer(story == null, Modifier.fillMaxSize()) { kept.SaveableStateProvider("stories") { Stories(stage, d, scroll, Modifier.fillMaxSize()) } }
            Layer(story != null, Modifier.fillMaxSize()) { Reader(stage, last, Modifier.fillMaxSize()) { stage.closeStory() } }
        }
    }
}

// --- Joining the bots --------------------------------------------------------------------------------------

/** The way of a pane: from outside until it touches the other one, giving way a little, and drifting apart. 1 is outside, 0 the touch, and -1 its place at the end. */
private fun rush(t: Float): Float = when {
    t < 0.367f -> 1 - (t / 0.367f).let { it * it * (1.6f - 0.6f * it) }
    t < 0.42f -> 0f
    else -> -swing((t - 0.42f) / 0.58f)
}

@Composable
private fun BoxScope.Joining(stage: Stage, d: ArenaState, p: Places) {
    Layer(stage.joining, Modifier.fillMaxSize()) {
        val time = remember { Animatable(0f) }
        LaunchedEffect(Unit) { delay(300); time.animateTo(1f, tween(3000, easing = LinearEasing)) }
        val high = if (p.fit.low) 120.dp else 158.dp
        val middle = p.h * Flights.CLASH_AT
        val far = p.h * 0.62f
        fun Modifier.racing(way: Int) = offset {
            val at = rush(time.value)
            IntOffset(0, (way * (if (at >= 0) at * far.toPx() else -at * 30.dp.toPx())).toInt())
        }
        val five = d.bots.sortedByDescending { it.equity }
        @Composable
        fun plate(way: Int, title: String, text: String, beads: List<String>) = Column(
            Modifier.align(Alignment.TopCenter).padding(top = if (way < 0) middle - high else middle).racing(way).width(minOf(p.w - 40.dp, 420.dp)).height(high).pane(Panes.plate, 34.dp),
            Arrangement.spacedBy(4.dp, Alignment.CenterVertically), Alignment.CenterHorizontally,
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) { beads.forEachIndexed { i, id -> Popping(1120 + i * 100) { Bead(id, 46.dp) } } }
            Say(title, Type.h1, Modifier.padding(top = 8.dp))
            Say(text, color = MUTED)
        }
        plate(-1, tr("Five bots"), tr("{0} leads with {1}", nameOf(five[0].id), "$" + number(five[0].equity, 0)), five.map { it.id })
        plate(1, tr("You"), tr("Start with {0}", "$" + number(d.you.equity, 0)), listOf(YOU))
    }
    val move = stage.first
    Layer(stage.joining, Modifier.fillMaxSize()) { Cry(if (move) "Your move" else "You’re in", if (move) "Open your first trade to take the sixth seat." else "Six seats, one market. May the best trader win.", p.top + if (p.fit.low) 10.dp else 70.dp, 1520) }
    Layer(stage.won, Modifier.fillMaxSize()) { Cry("You’re in", "Six seats, one market. May the best trader win.", if (p.fit.low) p.h * 0.55f else p.h * 0.64f, 0) }
}

/** Comes out of nothing, a little too large at first. */
@Composable
private fun Popping(wait: Int, content: @Composable () -> Unit) {
    val part = remember { Animatable(0f) }
    LaunchedEffect(Unit) { delay(wait.toLong()); part.animateTo(1f, tween(620, easing = androidx.compose.animation.core.CubicBezierEasing(0.3f, 1.6f, 0.5f, 1f))) }
    Box(Modifier.graphicsLayer { val s = 0.2f + 0.8f * part.value; scaleX = s; scaleY = s; alpha = part.value.coerceIn(0f, 1f) }) { content() }
}

@Composable
private fun Cry(title: String, text: String, top: Dp, wait: Int) {
    val part = remember { Animatable(0f) }
    LaunchedEffect(Unit) { delay(if (Motion.calm) 0 else wait.toLong()); part.animateTo(1f, tween(800, easing = EASE)) }
    Column(Modifier.fillMaxWidth().padding(top = top, start = 20.dp, end = 20.dp).graphicsLayer { val s = 1.35f - 0.35f * part.value; scaleX = s; scaleY = s; alpha = part.value }.semantics { liveRegion = LiveRegionMode.Polite }, horizontalAlignment = Alignment.CenterHorizontally) {
        Say(tr(title), Type.price.size(58.sp, 66.sp).copy(fontWeight = androidx.compose.ui.text.font.FontWeight(560)), align = TextAlign.Center)
        Say(tr(text), Type.h2.copy(fontWeight = Type.body.fontWeight), align = TextAlign.Center)
    }
}

// --- What comes up over the arena ----------------------------------------------------------------------------

/** One at a time: the last one goes back before the next one comes. What grew out of a card shrinks back into it. */
@Composable
private fun BoxScope.Modals(stage: Stage, d: ArenaState, p: Places, part: Animatable<Float, *>, covered: Boolean) {
    var shown by remember { mutableStateOf<Pair<Over, Question?>?>(null) }
    var from by remember { mutableStateOf<Rect?>(null) }
    val wanted = if (!covered) null else stage.over to if (stage.over == Over.ASK) stage.question else null
    @Suppress("UNCHECKED_CAST") val progress = part as Animatable<Float, androidx.compose.animation.core.AnimationVector1D>
    LaunchedEffect(wanted) {
        fun ms(n: Int) = if (Motion.calm) 0 else n
        val before = shown
        if (before != null && before != wanted) {
            if (before.first == Over.SEAT) from = stage.seats[stage.seat] // it folds back into the card or the row of the seat that is shown at the end, and only fades where that has none
            progress.animateTo(0f, tween(ms(if (from != null) 460 else 200), easing = EASE))
        }
        shown = wanted
        if (wanted != null) {
            if (before != wanted) from = stage.from
            progress.animateTo(1f, tween(ms(if (from != null) 640 else MOVE_MS), easing = EASE))
        }
    }
    // What lies below a card or a question is found again the way it was left. Once it is closed, it starts afresh.
    val kept = rememberSaveableStateHolder()
    LaunchedEffect(stage.pile) { for (o in Over.entries) if (o !in stage.pile) kept.removeState(o) }
    LaunchedEffect(p.w, p.h) { from = null } // where it grew out of is gone once the screen has another size
    val fit = p.fit
    val (what, question) = shown ?: return
    val grown = from
    val share = { part.value }
    // Beside it a touch closes it. The navigation next to a page hears its own.
    Box((if (!what.isPage) Modifier else if (fit.wide) Modifier.padding(start = p.chartLeft) else Modifier.padding(bottom = p.h - p.navTop)).fillMaxSize().pointerInput(what) { detectTapGestures { stage.dismiss(what) } })
    val small = what == Over.ASK || what == Over.OFFLINE
    val ime = WindowInsets.ime.asPaddingValues().calculateBottomPadding()
    val most = if (fit.low) 640.dp else if (what == Over.FIND) 460.dp else 520.dp
    val foot = max((ime + 8.dp).value, (p.h - p.pageFoot).value).dp // the end of a page, above the navigation or the keyboard
    val modifier = if (small) Modifier.align(Alignment.Center).padding(horizontal = 16.dp).width(minOf(p.w - 32.dp, 390.dp))
    else if (what.isPage) Modifier.align(Alignment.TopStart).padding(start = p.pageLeft(most), top = p.headTop, bottom = foot).width(p.pageWide(most)).fillMaxHeight()
    else if (what == Over.EVOLUTION) Modifier.align(Alignment.TopCenter).padding(top = p.headTop, bottom = ime).width(minOf(p.w - 20.dp, if (fit.low) 640.dp else 460.dp)).heightIn(max = p.h - p.headTop - max(ime.value, p.bottom.value).dp - 10.dp)
    else Modifier.align(Alignment.TopCenter).padding(top = p.headTop, bottom = max(ime.value, p.bottom.value).dp + 8.dp).width(minOf(p.w - 20.dp, if (fit.low) 640.dp else 520.dp)).fillMaxSize()
    CompositionLocalProvider(LocalShare provides if (grown == null) share else { { 1f } }) {
        Box(modifier.then(if (grown == null) Modifier.offset { IntOffset(0, ((1 - part.value) * 40.dp.toPx()).toInt()) } else Modifier).pane(Panes.sheet, 34.dp, grown, share)
            .graphicsLayer { alpha = if (grown == null) part.value else (part.value * 4 - 3).coerceIn(0f, 1f) }.clip(RoundedCornerShape(34.dp)).pointerInput(Unit) { detectTapGestures { } }) {
            Reading { kept.SaveableStateProvider(what) {
                when (what) {
                    Over.SEAT -> SeatDetails(stage, d, fit.low)
                    Over.SETTINGS -> SettingsSheet(stage, d)
                    Over.EVOLUTION -> EvolutionSheet(stage, d, fit.low)
                    Over.FIND -> Finder(stage, fit.low)
                    Over.OFFLINE -> Ask(stage, null)
                    Over.ASK -> Ask(stage, question)
                    else -> Unit
                }
            } }
        }
    }
}

@Composable
private fun BoxScope.Toasts(stage: Stage, p: Places) {
    val toast = stage.toast
    var last by remember { mutableStateOf(toast) }
    if (toast != null) last = toast
    val wide = if (p.fit.low) minOf(p.chartRight - p.chartLeft, 390.dp) else minOf(p.w - 24.dp, 390.dp)
    Layer(toast != null, (if (p.fit.low) Modifier.align(Alignment.TopStart).padding(start = p.chartLeft) else Modifier.align(Alignment.TopCenter)).padding(top = p.headTop)) {
        val t = last ?: return@Layer
        val part = remember(t) { Animatable(0f) }
        LaunchedEffect(t) { part.animateTo(1f, tween(MOVE_MS, easing = EASE)) }
        Row(
            Modifier.offset { IntOffset(0, ((1 - part.value) * -24.dp.toPx()).toInt()) }.width(wide).heightIn(min = 58.dp).clip(RoundedCornerShape(29.dp)).background(Color(12, 34, 47, 242)).lit(29.dp).padding(start = 11.dp, end = 18.dp, top = 8.dp, bottom = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
            Arrangement.spacedBy(11.dp), Alignment.CenterVertically,
        ) {
            Bead(t.seat, 34.dp)
            Column { Say(t.title, Type.h3, lines = 1); Say(t.text, Type.small, color = MUTED, lines = 1) }
        }
    }
}
