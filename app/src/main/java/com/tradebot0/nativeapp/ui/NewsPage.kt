package com.tradebot0.nativeapp.ui

import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.intelligence.moveSince
import com.tradebot0.nativeapp.intelligence.StoryView
import kotlinx.coroutines.delay
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/** A field to type into, with an icon and what belongs there in grey. secret: shown as dots, unless it is open. end: what stands at its right end. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Field(value: String, hint: String, modifier: Modifier = Modifier, icon: String? = null, style: TextStyle = Type.body, more: Modifier = Modifier, secret: Boolean = false, open: Boolean = false, high: Dp = 44.dp, end: @Composable () -> Unit = { }, change: (String) -> Unit) {
    val view = remember { BringIntoViewRequester() }
    var typing by remember { mutableStateOf(false) }
    LaunchedEffect(typing) { if (typing) { delay(400); view.bringIntoView() } } // all of it, once the keyboard has come up
    Row(modifier.bringIntoViewRequester(view).onFocusChanged { typing = it.hasFocus }.height(high).sunken(60.dp).padding(start = 15.dp, end = if (secret) 7.dp else 15.dp), Arrangement.spacedBy(9.dp), Alignment.CenterVertically) {
        icon?.let { Icon(it, 18.dp) }
        Box(Modifier.weight(1f), Alignment.CenterStart) {
            if (value.isEmpty()) Say(hint, style, color = MUTED, lines = 1)
            BasicTextField(
                value, change, more.fillMaxWidth().semantics { contentDescription = hint }, textStyle = style, singleLine = true, cursorBrush = SolidColor(TEXT),
                visualTransformation = if (secret && !open) androidx.compose.ui.text.input.PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
                keyboardOptions = if (secret) androidx.compose.foundation.text.KeyboardOptions(autoCorrectEnabled = false, keyboardType = androidx.compose.ui.text.input.KeyboardType.Password) else androidx.compose.foundation.text.KeyboardOptions.Default,
            )
        }
        end()
    }
}

/** A small button that is on or off. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Chip(text: String, on: Boolean, act: () -> Unit) {
    val view = remember { BringIntoViewRequester() }
    LaunchedEffect(on) { if (on) view.bringIntoView() } // the chosen one is never cut off at the edge
    Box(Modifier.bringIntoViewRequester(view).tap(act = act).height(34.dp).clip(RoundedCornerShape(50)).then(if (on) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(60.dp) else Modifier).padding(horizontal = 11.dp), Alignment.Center) { Say(text, Type.bold, lines = 1) }
}

@Composable
fun Stories(stage: Stage, d: ArenaState, scroll: LazyListState, modifier: Modifier = Modifier, chosen: String? = null, narrow: Boolean = false) {
    var search by rememberSaveable { mutableStateOf("") }
    var topic by rememberSaveable { mutableStateOf("all") }
    var order by rememberSaveable { mutableStateOf("new") }
    val all = d.stories
    val words = search.trim()
    val list = all.filter { (topic == "all" || it.domain == topic) && it.headline.contains(words, ignoreCase = true) }.let { if (order == "big") it.sortedByDescending { s -> s.urgency } else it }
    Column(modifier.pane(Panes.panel, 28.dp).padding(horizontal = 12.dp).padding(top = 12.dp), Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Field(search, tr(if (narrow) "Find" else "Search stories"), Modifier.weight(1f), "find") { search = it }
            Choice(tr("Sort by"), order, listOf("new" to tr("Newest"), "big" to tr("Impact")), Modifier.width(if (narrow) 138.dp else 150.dp), 44.dp) { order = it }
        }
        Row(Modifier.sideways(), Arrangement.spacedBy(2.dp)) {
            for ((key, name) in TOPICS) if (key == "all" || key == topic || all.any { it.domain == key }) Chip(tr(name), topic == key) { topic = key }
        }
        if (list.isEmpty()) Say(tr(if (all.isNotEmpty()) "No story matches. Clear the search or choose All." else "The first stories arrive about a minute after the start."), modifier = Modifier.padding(12.dp), color = MUTED)
        LazyColumn(Modifier.weight(1f).fading(), scroll, contentPadding = PaddingValues(bottom = 20.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            items(list, { it.id }) { s ->
                Column(
                    Modifier.animateItem().tap { stage.showStory(s.id) }.fillMaxWidth().clip(RoundedCornerShape(18.dp)).then(if (s.id == chosen) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(18.dp) else Modifier).padding(horizontal = 12.dp, vertical = 10.dp),
                    Arrangement.spacedBy(4.dp),
                ) {
                    Line(tr("{0}, {1}", topicOf(s), ago(s.ts)), leaning(s.sentiment), Modifier, Type.small, Type.smallBold, leanTone(s.sentiment))
                    Say(s.headline, Type.h2.size(16.sp, 22.sp))
                }
            }
        }
    }
}

@Composable
fun Gauge(name: String, text: String, color: Color, at: Double, from: String, to: String, modifier: Modifier, middle: Boolean = false) = Column(modifier) {
    Line(name, text, Modifier, Type.small, Type.smallBold, color, TEXT)
    Track(at, Modifier.fillMaxWidth().padding(vertical = 5.dp), if (middle) listOf(50.0) else emptyList(), "$name $text")
    Line(from, to, Modifier, Type.small, Type.small, MUTED)
}

/** One story, and the full article as far as Gemini has written it. */
@Composable
fun Reader(stage: Stage, story: StoryView?, modifier: Modifier = Modifier, low: Boolean = false, back: (() -> Unit)? = null) = Column(modifier.pane(Panes.reader, 30.dp)) {
    val browse = rememberBrowser()
    val charts = stage.arena?.candles.orEmpty()
    val price = stage.arena?.quote?.price ?: 0.0
    if (story == null) return@Column Box(Modifier.fillMaxSize().padding(24.dp), Alignment.Center) { Say(tr("The first stories arrive about a minute after the start."), Type.article, color = MUTED) }
    val article = stage.articles[story.id]
    Column(Modifier.fillMaxSize().upward(remember(story.id) { androidx.compose.foundation.ScrollState(0) }, 34.dp).padding(horizontal = 20.dp).padding(top = 16.dp, bottom = 32.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            back?.let { Round("back", tr("Back"), size = 40.dp, act = it) }
            Say(tr("{0}, {1}, {2}", topicOf(story), heard(story.source), ago(story.ts)), Type.body, color = MUTED)
        }
        Swap(story.headline, Modifier.padding(top = 10.dp)) { Say(it, if (low) Type.title.size(21.sp, 27.sp) else Type.title.size(26.sp, 32.sp)) }
        Row(Modifier.padding(top = 16.dp).clip(RoundedCornerShape(20.dp)).background(WELL).padding(14.dp), Arrangement.spacedBy(20.dp)) {
            Gauge(tr("Lean"), leaning(story.sentiment), leanTone(story.sentiment), 50 + story.sentiment * 50, tr("Bearish"), tr("Bullish"), Modifier.weight(1f), true)
            Gauge(tr("Urgency"), tr("{0} of 10", story.urgency), TEXT, story.urgency * 10.0, tr("Can wait"), tr("Act now"), Modifier.weight(1f))
        }
        val moved = moveSince(charts, story.ts, price)
        Row(Modifier.fillMaxWidth().padding(top = 12.dp, start = 4.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            if (moved != null) Row(horizontalArrangement = Arrangement.spacedBy(7.dp)) { Say(tr("ETH since then"), Type.body, color = MUTED); Digits(percent(moved), Type.bold, color = tone(moved)) } else Spacer(Modifier.width(1.dp))
            if (story.link.isNotEmpty()) Button(tr("Original"), kind = Kind.PLAIN, high = 34.dp, style = Type.bold, end = "link", pad = 4.dp) { browse(story.link) }
        }
        Swap(story.summary, Modifier.padding(top = 12.dp)) { Summary(it) }
        if (article != null && article.text.isNotEmpty()) Unroll(story.id, article.state == Article.State.LOADING) {
            ArticleText(article.text, Modifier.fillMaxWidth().padding(top = 18.dp))
        }
        if (article?.state == Article.State.LOADING) Column(Modifier.padding(top = 18.dp)) {
            if (article.text.isEmpty()) Row { Filled("Gemini is reading the story, {0} s", Type.body, MUTED, article.seconds.toString()) } else Row { Filled("Gemini is writing the full article, {0}", Type.body, MUTED, "${article.share}%") }
            Box(Modifier.padding(top = 8.dp).fillMaxWidth().height(14.dp).sunken(7.dp).padding(2.dp)) {
                val part = remember { Animatable(0f) }
                val waits = article.text.isEmpty()
                LaunchedEffect(article.share) { part.animateTo(article.share / 100f, tween(MOVE_MS, easing = EASE)) }
                // Until the first words come nobody knows how far it is: then light runs along the bar.
                if (waits) { val run by rememberInfiniteTransition(label = "wait").animateFloat(0f, 1f, infiniteRepeatable(tween(1500, easing = LinearEasing)), label = "run"); Box(Modifier.fillMaxSize().clip(RoundedCornerShape(5.dp)).drawBehind { val wide = size.width * 0.4f; val x = run * (size.width + wide) - wide; drawRect(Brush.horizontalGradient(0f to Color.Transparent, 0.5f to ACCENT, 1f to Color.Transparent, startX = x, endX = x + wide)) }) }
                else Box(Modifier.fillMaxWidth(max(0.04f, part.value)).height(10.dp).clip(RoundedCornerShape(5.dp)).background(ACCENT))
            }
        }
        if (article?.state == Article.State.FAILED && !article.ahead) Column(Modifier.padding(top = 18.dp), Arrangement.spacedBy(10.dp)) {
            val keyless = article.reason == "AI offline"
            Say(if (keyless) tr("Gemini can write the full article once a key is added.") else tr("The full article is not available: {0}", heard(article.reason)), color = MUTED)
            if (keyless) Button(tr("Open settings"), high = 40.dp) { stage.open(Over.SETTINGS) } else Button(tr("Try again"), high = 40.dp) { stage.readArticle(story.id) }
        }
        if (story.actions.isNotEmpty()) Column(Modifier.padding(top = 24.dp), Arrangement.spacedBy(12.dp)) {
            Say(tr("What the bots did since"), Type.h1)
            for (a in story.actions) Row(horizontalArrangement = Arrangement.spacedBy(11.dp)) {
                Bead(a.seat, 26.dp)
                Column { Say(nameOf(a.seat), Type.bold); Say(tr("{0}, {1}", heard(a.action), a.time), color = MUTED) }
            }
        }
    }
}

/**
 * The text of an article opens from its first line to where it is written by now, as if light came down over the page. What
 * stands below comes along. While it is written the last line stays hidden: it still grows.
 */
@Composable
private fun Unroll(id: String, writing: Boolean, content: @Composable () -> Unit) {
    val density = LocalDensity.current
    val edge = with(density) { 84.dp.toPx() }
    val line = with(density) { 27.sp.toPx() }
    var full by remember(id) { mutableIntStateOf(0) }
    val open = remember(id) { Animatable(0f) }
    LaunchedEffect(full, writing) {
        if (full == 0) return@LaunchedEffect
        val goal = if (writing) max(open.value, full - line) else full + edge
        val way = goal - open.value
        if (Motion.calm) open.snapTo(goal) else if (writing) open.animateTo(goal, tween(560, easing = LinearEasing)) else open.animateTo(goal, tween(min(1600f, 500 + way / density.density).toInt(), easing = EASE))
    }
    Box(Modifier.layout { it, limits ->
        val part = it.measure(limits)
        if (part.height != full) full = part.height
        layout(part.width, min(part.height.toFloat(), open.value).roundToInt()) { part.place(0, 0) }
    }.graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen; clip = true }.drawWithContent {
        drawContent()
        if (open.value < full + edge) drawRect(Brush.verticalGradient(0f to Color.Black, 1f to Color.Transparent, startY = open.value - edge, endY = open.value), blendMode = BlendMode.DstIn)
    }) { content() }
}
