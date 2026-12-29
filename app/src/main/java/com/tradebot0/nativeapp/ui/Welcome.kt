package com.tradebot0.nativeapp.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibilityScope
import androidx.compose.animation.ContentTransform
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.ExperimentalAnimationApi
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.calculateEndPadding
import androidx.compose.foundation.layout.calculateStartPadding
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.intelligence.LANGUAGES

private val STEPS = listOf(Page.LANGUAGE, Page.KEY, Page.LOOK)

/** The way in: the sun rises while the app gets ready, and stops where the chart shows the newest price. */
@Composable
fun Welcome(stage: Stage, fit: Fit, inset: PaddingValues) = Box(Modifier.fillMaxSize()) {
    val page = stage.page
    Layer(page == Page.START, Modifier.fillMaxSize().padding(inset)) {
        Column(Modifier.padding(start = 26.dp, top = if (fit.low) 30.dp else 120.dp)) {
            Say("TradeBot0", Type.price.size(if (fit.w < 380.dp) 54.sp else 62.sp, 76.sp).copy(fontWeight = androidx.compose.ui.text.font.FontWeight(540)))
            Row(Modifier.padding(top = 10.dp, start = 4.dp), Arrangement.spacedBy(14.dp)) {
                Digits("${stage.progress}%", Type.h2)
                Swap(stage.step) { Say(tr(it), Type.h2.copy(fontWeight = Type.body.fontWeight)) }
            }
        }
    }
    Layer(page in STEPS, Modifier.fillMaxSize()) { Steps(stage, fit, inset) }
}

/** How the lines of a step come and go. way: 1 on the way forward, when the next step comes from the right, and -1 on the way back. */
private class Turn(private val scope: AnimatedVisibilityScope, private val way: Int) {
    /** late: the lines come one after another, the first with 0. */
    @OptIn(ExperimentalAnimationApi::class)
    fun line(late: Int): Modifier = with(scope) {
        val wait = 110 + late * 55
        Modifier.animateEnterExit(
            slideInHorizontally(tween(TURN_MS - 110, wait, EASE)) { way * it / 3 } + fadeIn(tween(320, wait)),
            slideOutHorizontally(tween(300, easing = EASE)) { -way * it / 7 } + fadeOut(tween(170)),
        )
    }
}

/** One step gives way to the next. */
@Composable
private fun Turning(step: Page, way: Int, modifier: Modifier = Modifier, content: @Composable Turn.(Page) -> Unit) = AnimatedContent(
    step, modifier, { ContentTransform(EnterTransition.None, ExitTransition.None, sizeTransform = null) }, label = "step",
) { shown -> Turn(this, way).content(shown) }

/**
 * Language, key and look. One pane of glass stays for all of them and takes on the size of each. From one step to the next
 * its lines pass one after another, while light and a wave run out over the sea from the button that was pressed and the
 * sun climbs on (see Dawn in Screen.kt). The keyboard lifts the pane, and the words above make way.
 */
@Composable
private fun Steps(stage: Stage, fit: Fit, inset: PaddingValues) {
    var step by remember { mutableStateOf(STEPS.first()) }
    var way by remember { mutableStateOf(1) }
    if (stage.page in STEPS && stage.page != step) { way = if (STEPS.indexOf(stage.page) > STEPS.indexOf(step)) 1 else -1; step = stage.page }
    var accepted by rememberSaveable { mutableStateOf(false) }
    var key by remember { mutableStateOf("") }
    val ime = WindowInsets.ime
    Layout(listOf(
        {
            Turning(step, way) { shown ->
                val (title, text) = when (shown) {
                    Page.LANGUAGE -> "Choose a language" to "Five trading bots and you, on live ETH prices with virtual money."
                    Page.KEY -> "Should the bots read the news?" to "With a Gemini key, TradeBot0 reads the headlines and stops trades that go against strong news. Without one, the bots trade on prices alone."
                    else -> "How should it look?" to "You can change it at any time in Settings."
                }
                Column {
                    Say(tr("{0} of {1}#step", STEPS.indexOf(shown) + 1, STEPS.size), modifier = line(0), color = MUTED)
                    Say(tr(title), Type.title.size(34.sp, 41.sp), Modifier.padding(top = 8.dp).then(line(1)))
                    Say(tr(text), Type.body.size(16.sp, 24.sp), Modifier.padding(top = 10.dp).then(line(2)))
                }
            }
        },
        {
            Box(Modifier.pane(Panes.first, 32.dp).clip(RoundedCornerShape(32.dp))) {
                Turning(step, way, Modifier.fillMaxWidth()) { shown ->
                    Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(18.dp), Arrangement.spacedBy(12.dp)) {
                        when (shown) {
                            Page.LANGUAGE -> LanguageStep(stage, accepted, { line(it) }) { accepted = it }
                            Page.KEY -> KeyStep(stage, key, { line(it) }) { key = it }
                            else -> LookStep(stage) { line(it) }
                        }
                    }
                }
            }
        },
    ), Modifier.fillMaxSize()) { (texts, forms), limits ->
        val w = limits.maxWidth
        val h = limits.maxHeight
        val top = inset.calculateTopPadding().roundToPx()
        val bar = inset.calculateBottomPadding().roundToPx()
        val typed = ime.getBottom(this)
        val up = maxOf(bar, typed)
        val most = 460.dp.roundToPx()
        if (fit.wide) {
            // Side by side, and in the middle of what the keyboard leaves.
            val start = inset.calculateStartPadding(LayoutDirection.Ltr).roundToPx() + 30.dp.roundToPx()
            val each = (w - start - inset.calculateEndPadding(LayoutDirection.Ltr).roundToPx() - 60.dp.roundToPx()) / 2
            val room = h - top - up - 16.dp.roundToPx()
            val text = texts.first().measure(Constraints(minWidth = each, maxWidth = each))
            val form = forms.first().measure(Constraints(minWidth = minOf(each, most), maxWidth = minOf(each, most), maxHeight = room))
            layout(w, h) {
                fun middle(high: Int) = top + 8.dp.roundToPx() + (room - high) / 2
                text.placeWithLayer(start, middle(text.height).coerceAtLeast(top + 8.dp.roundToPx())) { alpha = (1 - (text.height - room) / 40.dp.toPx()).coerceIn(0f, 1f) }
                form.place(start + each + 30.dp.roundToPx(), middle(form.height))
            }
        } else {
            val side = 14.dp.roundToPx()
            val wide = w - 2 * side
            val head = top + (if (fit.tight) 18.dp else 46.dp).roundToPx()
            val foot = h - up - 14.dp.roundToPx()
            val text = texts.first().measure(Constraints(minWidth = wide - 20.dp.roundToPx(), maxWidth = wide - 20.dp.roundToPx()))
            // As far as the keyboard is up the pane may take the place of the words.
            val part = ((typed - bar) / 120.dp.toPx()).coerceIn(0f, 1f)
            val beside = foot - head - text.height - 16.dp.roundToPx()
            val alone = foot - top - 10.dp.roundToPx()
            val form = forms.first().measure(Constraints(minWidth = minOf(wide, most), maxWidth = minOf(wide, most), maxHeight = (beside + (alone - beside) * part).toInt().coerceIn(minOf(alone, 240.dp.roundToPx()).coerceAtLeast(0), alone.coerceAtLeast(0))))
            layout(w, h) {
                val at = foot - form.height
                val y = minOf(head, at - 14.dp.roundToPx() - text.height)
                text.placeWithLayer(side + 10.dp.roundToPx(), y) { alpha = (1 - (top - y) / 44.dp.toPx()).coerceIn(0f, 1f) }
                form.place((w - form.width) / 2, at)
            }
        }
    }
}

/** The button that leads on. The light of the next step comes out of it. */
@Composable
private fun Onward(text: String, modifier: Modifier, enabled: Boolean = true, go: (Rect?) -> Unit) {
    var box by remember { mutableStateOf<Rect?>(null) }
    Button(text, modifier.fillMaxWidth().whereabouts { box = it }, Kind.MAIN, Type.h2, enabled = enabled, high = 54.dp) { go(box) }
}

@Composable
private fun LanguageStep(stage: Stage, accepted: Boolean, line: (Int) -> Modifier, accept: (Boolean) -> Unit) {
    var reading by remember { mutableStateOf(false) }
    if (reading) {
        BackHandler { reading = false }
        return Column(Modifier.height(420.dp).verticalScroll(rememberScrollState()), Arrangement.spacedBy(10.dp)) { Document("Terms" to stage.document("TERMS")) { reading = false } }
    }
    LANGUAGES.forEachIndexed { i, (id, name) ->
        val on = stage.look.language == id
        Row(
            line(i).tap(role = Role.RadioButton) { stage.talk(id) }.fillMaxWidth().height(52.dp).clip(RoundedCornerShape(18.dp)).background(if (on) Color.White.copy(alpha = 0.2f) else WELL).then(if (on) Modifier.lit(18.dp) else Modifier).padding(horizontal = 18.dp),
            Arrangement.SpaceBetween, Alignment.CenterVertically,
        ) { Say(name, Type.h2); if (on) Icon("check", 20.dp, ACCENT, 2.6f) }
    }
    Row(line(3).fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Row(Modifier.weight(1f).tap(role = Role.Checkbox) { accept(!accepted) }.height(44.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            Box(Modifier.size(22.dp).clip(RoundedCornerShape(7.dp)).background(if (accepted) ACCENT else WELL).lit(7.dp), Alignment.Center) { if (accepted) Icon("check", 19.dp, INK, 3f) }
            Say(tr("I accept the terms of use"))
        }
        Button(tr("Read"), kind = Kind.PLAIN, style = Type.bold, high = 40.dp) { reading = true }
    }
    Onward(tr("Next"), line(4), accepted) { stage.turn(Page.KEY, it) }
}

@Composable
private fun KeyStep(stage: Stage, key: String, line: (Int) -> Modifier, type: (String) -> Unit) {
    val browse = rememberBrowser()
    val good = stage.hasKey && key.isBlank() // tested, and saved for that reason
    Row(line(0).fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
        Say(tr("Gemini API key"), Type.h1, Modifier.weight(1f), lines = 1)
        Button(tr("Get a free key"), kind = Kind.PLAIN, high = 36.dp, style = Type.bold, end = "link", pad = 4.dp) { browse(KEY_PAGE) }
    }
    Box(line(1)) { KeyEntry(stage, key, tr(if (good) "Key saved" else "Paste a key"), tr(if (good) "A key is saved" else "Android encrypts it on this phone. You can change it later in Settings"), type) }
    Onward(tr("Next"), line(2), good && stage.busy.isEmpty()) { stage.turn(Page.LOOK, it) }
    Row(line(3).fillMaxWidth(), Arrangement.spacedBy(6.dp)) {
        Button(tr("Back"), if (good) Modifier.weight(1f) else Modifier, Kind.PLAIN) { stage.turn(Page.LANGUAGE) }
        if (!good) Button(tr("Go on without a key"), Modifier.weight(1f), Kind.PLAIN, enabled = stage.busy.isEmpty(), pad = 8.dp) { stage.keySaid = null; stage.turn(Page.LOOK) }
    }
}

@Composable
private fun LookStep(stage: Stage, line: (Int) -> Modifier) {
    Say(tr("Background"), Type.h1, line(0))
    Box(line(1)) { Skies(stage) }
    Onward(tr("Start trading"), line(2)) { stage.finishSetup(it) }
    Button(tr("Back"), line(3).fillMaxWidth(), Kind.PLAIN) { stage.turn(Page.KEY) }
}

private const val TURN_MS = 640
