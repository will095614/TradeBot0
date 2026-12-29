package com.tradebot0.nativeapp.ui

import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.data.FillView
import com.tradebot0.nativeapp.data.SeatView
import com.tradebot0.nativeapp.intelligence.AiStatus
import com.tradebot0.nativeapp.intelligence.modelName
import kotlin.math.abs

/* The panels beside the chart: how the market moves, the trades and standings, and next to the news the direction and Gemini. */

@Composable
private fun Stat(name: String, value: String) = Column { Say(name, Type.small, color = MUTED, lines = 1); Say(value, Type.h2, lines = 1) }

@Composable
fun Market(stage: Stage, d: ArenaState, modifier: Modifier = Modifier, short: Boolean = false) {
    val x = d.market
    val m = d.direction
    Column(modifier.pane(Panes.panel, 28.dp).padding(horizontal = 18.dp, vertical = 15.dp), Arrangement.spacedBy(if (short) 9.dp else 13.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            Say(tr("Market read"), Type.h2)
            Row(Modifier.tap { stage.allNews() }, Arrangement.spacedBy(4.dp), Alignment.CenterVertically) { Say(tr("All news"), Type.bold); Icon("right", 15.dp) }
        }
        d.stories.firstOrNull()?.let { story ->
            Column(Modifier.tap { stage.showStory(story.id) }, Arrangement.spacedBy(4.dp)) {
                Swap(story.headline) { Say(it, Type.h2, lines = 2, room = 2) }
                Say(tr("{0}, {1}. {2}", topicOf(story), ago(story.ts), leaning(story.sentiment)), Type.small, color = MUTED)
            }
        }
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
            Stat(tr("Direction"), tr(DIRECTIONS.getValue(m.bias).first))
            Stat(tr("Risk size"), number(m.risk) + "x")
            Stat(tr("Entries blocked"), tr("{0} today", m.blockedToday))
        }
        class Meter(val name: String, val at: Double, val text: String, val marks: List<Double>, val hint: String)
        val meters = listOf(
            Meter("Momentum", x.rsi, "RSI " + number(x.rsi, 1), listOf(30.0, 70.0), "Below 30 is oversold, above 70 overbought"),
            Meter("Trend clarity", (x.straightness ?: 0.0) * 100, x.straightness?.let { number(it) } ?: tr("Not yet"), listOf(x.straightEnough * 100), "Below the mark the trend bots stay out"),
            Meter("Swing size", x.swing / d.quote.price.coerceAtLeast(1.0) / 0.004 * 100, "$" + number(x.swing), emptyList(), "How far a one minute candle usually moves"),
            Meter("Leverage used", x.leverageUsed / 3 * 100, number(x.leverageUsed) + "x", listOf(100 / 3.0, 200 / 3.0), "All bots together"),
        )
        Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
            var asked by remember { mutableStateOf("") } // the one that is explained
            for (meter in if (short) meters.take(2) else meters) Column(Modifier.tap(tr(meter.hint)) { asked = if (asked == meter.name) "" else meter.name }) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Say(tr(meter.name), Type.small, Modifier.width(92.dp), lines = 1)
                    Track(meter.at, Modifier.weight(1f), meter.marks, "${tr(meter.name)} ${meter.text}")
                    Say(meter.text, Type.smallBold, Modifier.width(62.dp), align = TextAlign.End, lines = 1)
                }
                AnimatedVisibility(asked == meter.name) { Say(tr(meter.hint), Type.small, Modifier.padding(top = 3.dp), color = MUTED) }
            }
        }
    }
}

// --- Trades and standings --------------------------------------------------------------------------------

@Composable
fun Log(stage: Stage, d: ArenaState, export: () -> Unit, modifier: Modifier = Modifier) {
    var tab by rememberSaveable { mutableStateOf("trades") }
    Column(modifier.pane(Panes.panel, 28.dp).padding(horizontal = 13.dp).padding(top = 12.dp), Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Choice(tr("Panel content"), tab, listOf("trades" to tr("Trades"), "standings" to tr("Standings"), "activity" to tr("Activity")), Modifier.weight(1f)) { tab = it }
            Round("save", tr("Export trades as CSV"), size = 42.dp, act = export)
        }
        Swap(tab, Modifier.weight(1f).fillMaxWidth()) { shown ->
            when (shown) {
                "trades" -> Trades(d.fills)
                "standings" -> Standings(stage, d)
                else -> Activity(stage, d)
            }
        }
    }
}

@Composable
private fun Trades(fills: List<FillView>) {
    if (fills.isEmpty()) return Say(tr("No trades yet. The bots look for a setup each time a candle closes, and that can take hours."), Type.body, Modifier.padding(horizontal = 8.dp, vertical = 16.dp), color = MUTED)
    LazyColumn(Modifier.fillMaxSize().fading(), contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 6.dp, vertical = 2.dp)) {
        items(fills, { it.seq }) { f ->
            val w = fillWords(f)
            Column(Modifier.animateItem()) {
                if (f !== fills.first()) Rule()
                Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
                    Bead(f.seat, 25.dp)
                    Column(Modifier.weight(1f)) { Say(w.act, Type.bold, lines = 1); Say(w.why, Type.small, color = MUTED, lines = 1) }
                    Column(horizontalAlignment = Alignment.End) { Say(w.result, Type.bold, color = tone(w.tone)); Say(tr("{0}, {1}", number(f.price), f.time), Type.small, color = MUTED) }
                }
            }
        }
    }
}

@Composable
fun Rule() = Spacer(Modifier.fillMaxWidth().height(1.dp).background(Color.White.copy(alpha = 0.1f)))

private class Heading(val key: String, val name: String, val wide: Int, val by: (SeatView) -> Double, val text: (SeatView) -> String, val tone: (SeatView) -> Double = { 0.0 })

private val COLUMNS = listOf(
    Heading("equity", "Equity", 74, { it.equity }, { "$" + number(it.equity, 0) }),
    Heading("roi", "Return#gain", 66, { it.roiPct }, { percent(it.roiPct) }, { it.roiPct }),
    Heading("open", "Open#result", 62, { it.unrealized }, { if (it.side != 0) dollars(it.unrealized) else tr("None") }),
    Heading("drop", "Drop", 50, { -it.maxDdPct }, { number(it.maxDdPct, 1) + "%" }),
    Heading("won", "Won", 50, { if (it.closedTrades > 0) it.winRatePct else -1.0 }, { if (it.closedTrades > 0) number(it.winRatePct, 0) + "%" else tr("None") }),
    Heading("sharpe", "Sharpe", 58, { it.sharpe }, { if (it.closedTrades > 0) number(it.sharpe) else tr("None") }),
    Heading("fitness", "Fitness", 62, { it.fitness }, { number(it.fitness, 1) }),
)

/** The seats, sorted by what the user presses. The columns can be pushed aside; the beads stay. */
@Composable
private fun Standings(stage: Stage, d: ArenaState) {
    var sort by rememberSaveable { mutableStateOf("equity") }
    val rows = d.field(stage.look.compete).sortedByDescending(COLUMNS.first { it.key == sort }.by)
    val push = rememberScrollState()
    val boxes = remember { HashMap<String, Rect>() }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 4.dp)) {
        item("head") {
            Row(Modifier.height(32.dp), verticalAlignment = Alignment.CenterVertically) {
                Spacer(Modifier.width(34.dp))
                Row(Modifier.horizontalScroll(push)) { for (c in COLUMNS) Box(Modifier.width(c.wide.dp).tap { sort = c.key }, Alignment.CenterEnd) { Say(tr(c.name), if (sort == c.key) Type.smallBold else Type.small, color = if (sort == c.key) Color.White else MUTED, lines = 1) } }
            }
        }
        items(rows, { it.id }) { r ->
            DisposableEffect(Unit) { onDispose { boxes.remove(r.id) } }
            Column(Modifier.animateItem()) {
                Rule()
                Row(Modifier.height(40.dp), verticalAlignment = Alignment.CenterVertically) {
                    Bead(r.id, 26.dp, Modifier.whereabouts { boxes[r.id] = it }.tap(tr("{0} details", nameOf(r.id))) { stage.details(r.id, boxes[r.id], boxes) })
                    Spacer(Modifier.width(8.dp))
                    Row(Modifier.horizontalScroll(push)) { for (c in COLUMNS) Box(Modifier.width(c.wide.dp), Alignment.CenterEnd) { Say(c.text(r), if (c.key == "equity" || c.key == "roi") Type.smallBold.size(13.sp) else Type.small.size(13.sp), color = tone(c.tone(r)), lines = 1) } }
                }
            }
        }
    }
}

@Composable
private fun Activity(stage: Stage, d: ArenaState) = Column(Modifier.fillMaxSize().padding(horizontal = 6.dp), Arrangement.spacedBy(2.dp)) {
    Say(tr("Trades in the last hour, five minutes per dot"), Type.small, color = MUTED)
    for (r in d.seats().sortedByDescending { it.equity }) {
        val counts = d.activity[r.id] ?: List(12) { 0 }
        Row(Modifier.weight(1f, fill = false).height(38.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
            Bead(r.id, 25.dp)
            Row(Modifier.weight(1f)) {
                for (n in counts) Box(Modifier.weight(1f), Alignment.Center) {
                    val wide by animateDpAsState(if (n > 0) (8 + minOf(3, n) * 4).dp else 5.dp, tween(280), label = "dot")
                    Box(Modifier.size(wide).clip(CircleShape).background(if (n > 0) SEATS.getValue(r.id).color else Color.White.copy(alpha = 0.22f)))
                }
            }
            Say(counts.sum().toString(), Type.bold, Modifier.width(18.dp), align = TextAlign.End)
        }
    }
    Row(Modifier.fillMaxWidth().padding(start = 35.dp, end = 28.dp, bottom = 10.dp), Arrangement.SpaceBetween) { Say(tr("1 hour ago"), Type.small, color = MUTED); Say(tr("Now"), Type.small, color = MUTED) }
}

// --- Next to the news --------------------------------------------------------------------------------------------

/** Which way the bots may go, and what the news of the last hour say. low: on a phone on its side it may be pushed up. */
@Composable
fun DirectionPanel(d: ArenaState, modifier: Modifier = Modifier, low: Boolean = false) {
    val m = d.direction
    val (short, title, text) = DIRECTIONS.getValue(m.bias)
    val w = m.weight
    Column(modifier.pane(Panes.panel, 28.dp).then(if (low) Modifier.upward() else Modifier).padding(horizontal = 18.dp, vertical = 14.dp), Arrangement.spacedBy(12.dp)) {
        Column {
            Say(tr("Market direction"), Type.small, color = MUTED)
            Swap(m.bias) { Say(tr(title), Type.title.size(27.sp, 34.sp), lines = 1) }
            OneOf(tr(text), DIRECTIONS.values.map { tr(it.third) }, Type.body, Modifier.padding(top = 4.dp), MUTED)
        }
        val stats = listOf(tr("Direction") to tr(short), tr("Risk size") to number(m.risk) + "x", tr("Confidence") to number(m.confidence * 100, 0) + "%", tr("Entries blocked") to tr("{0} today", m.blockedToday))
        androidx.compose.foundation.layout.BoxWithConstraints {
            val room = maxWidth / LocalDensity.current.fontScale
            if (room >= (if (Words.inEnglish) 300.dp else 250.dp)) Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) { for ((name, v) in stats) Stat(name, v) }
            else Column(verticalArrangement = Arrangement.spacedBy(8.dp)) { for (row in stats.chunked(2)) Row { for ((name, v) in row) Box(Modifier.weight(1f)) { Stat(name, v) } } }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
            Gauge(tr("Lean"), if (w.shares.isEmpty()) tr("None yet") else leaning(w.lean), leanTone(w.lean), 50 + w.lean * 50, tr("Bearish"), tr("Bullish"), Modifier.weight(1f), true)
            Gauge(tr("Urgency"), if (w.shares.isEmpty()) tr("None yet") else tr("{0} of 10", number(w.urgency, 1)), TEXT, w.urgency * 10, tr("Can wait"), tr("Act now"), Modifier.weight(1f))
        }
    }
}

/** What stands behind the direction: the stories of the last hour, those that weigh most first, and what each bot does meanwhile. */
@Composable
fun Reasons(stage: Stage, d: ArenaState, modifier: Modifier = Modifier) {
    var tab by rememberSaveable { mutableStateOf("stories") }
    Column(modifier.pane(Panes.panel, 28.dp).padding(horizontal = 13.dp).padding(top = 12.dp), Arrangement.spacedBy(6.dp)) {
        Choice(tr("Panel content"), tab, listOf("stories" to tr("What weighs"), "bots" to tr("What the bots do")), Modifier.fillMaxWidth(), 38.dp) { tab = it }
        Swap(tab, Modifier.weight(1f).fillMaxWidth()) { if (it == "stories") Weights(stage, d) else Doings(stage, d) }
    }
}

@Composable
private fun Weights(stage: Stage, d: ArenaState) {
    val shares = d.direction.weight.shares.mapNotNull { (id, share) -> d.stories.firstOrNull { it.id == id }?.let { it to share } }
    if (shares.isEmpty()) return Say(tr("No news in the last hour. Older stories no longer count toward the direction."), Type.body, Modifier.padding(horizontal = 8.dp, vertical = 12.dp), color = MUTED)
    LazyColumn(Modifier.fillMaxSize().fading(), contentPadding = androidx.compose.foundation.layout.PaddingValues(start = 6.dp, end = 6.dp, bottom = 22.dp)) {
        items(shares, { it.first.id }) { (story, share) ->
            Column(Modifier.animateItem()) {
                if (story !== shares.first().first) Rule()
                Row(Modifier.tap { stage.showStory(story.id) }.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                    Column(Modifier.weight(1f), Arrangement.spacedBy(2.dp)) {
                        Say(story.headline, Type.bold, lines = 2)
                        Say(tr("{0}, {1}", topicOf(story), ago(story.ts)), Type.small, color = MUTED, lines = 1)
                    }
                    Column(horizontalAlignment = Alignment.End) {
                        Say(number(share * 100, 0) + "%", Type.bold, lines = 1)
                        Say(leaning(story.sentiment), Type.small, color = leanTone(story.sentiment), lines = 1)
                    }
                }
            }
        }
    }
}

@Composable
private fun Doings(stage: Stage, d: ArenaState) {
    val rows = d.bots.sortedByDescending { it.equity }
    val boxes = remember { HashMap<String, Rect>() }
    LazyColumn(Modifier.fillMaxSize().fading(), contentPadding = androidx.compose.foundation.layout.PaddingValues(start = 6.dp, end = 6.dp, bottom = 22.dp)) {
        items(rows, { it.id }) { r ->
            DisposableEffect(Unit) { onDispose { boxes.remove(r.id) } }
            Column(Modifier.animateItem()) {
                if (r !== rows.first()) Rule()
                Row(Modifier.whereabouts { boxes[r.id] = it }.tap(tr("{0} details", nameOf(r.id))) { stage.details(r.id, boxes[r.id], boxes) }.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
                    Bead(r.id, 26.dp)
                    Column(Modifier.weight(1f)) { Say(nameOf(r.id), Type.bold, lines = 1); Say(if (r.side != 0 || r.stopped) holds(r) else heard(r.intent), Type.small, color = MUTED, lines = 1) }
                    if (r.side != 0) Digits(dollars(r.unrealized), Type.bold, color = tone(r.unrealized))
                }
            }
        }
    }
}

/** How Gemini does, in one line, so that the news and the bots have the room. Pressed, it opens and tells the rest. */
@Composable
fun GeminiLine(stage: Stage, d: ArenaState, modifier: Modifier = Modifier) {
    val a = d.ai
    val key = stage.hasKey
    val trouble = if (key) troubleWith(d) else ""
    var open by rememberSaveable { mutableStateOf(false) }
    val turned by animateFloatAsState(if (open) 180f else 0f, tween(if (Motion.calm) 0 else 280), label = "open")
    Column(modifier.pane(Panes.panel, 26.dp).padding(start = 18.dp, end = 9.dp)) {
        Row(Modifier.fillMaxWidth().height(54.dp), Arrangement.spacedBy(9.dp), Alignment.CenterVertically) {
            Row(Modifier.weight(1f).tap(tr("Gemini in detail")) { open = !open }, Arrangement.spacedBy(9.dp), Alignment.CenterVertically) {
                Dot(if (trouble.isNotEmpty()) DOWN else if (a.online) UP else Color.White.copy(alpha = 0.5f))
                Column(Modifier.weight(1f, fill = false)) {
                    Say(if (key) modelName(a.modelInUse) else "Gemini", Type.h3, lines = 1)
                    Say(if (trouble.isNotEmpty()) trouble else tr(if (a.reading) "Reading the news" else if (a.online) "Connected" else if (key) "Not connected" else "No key"), Type.small, color = if (trouble.isNotEmpty()) WARN else MUTED, lines = 1)
                }
                Icon("down", 16.dp, MUTED, 2.2f, Modifier.graphicsLayer { rotationZ = turned })
            }
            if (key) Again(a.reading) { stage.refreshNews() } else Button(tr("Add a key"), kind = Kind.MAIN, high = 36.dp, style = Type.bold, pad = 14.dp) { stage.open(Over.SETTINGS) }
        }
        if (open) Column(Modifier.padding(end = 9.dp, bottom = 14.dp), Arrangement.spacedBy(9.dp)) {
            if (key && a.online && a.modelInUse != a.model) Say(tr("{0} takes no more requests for now, so {1} reads the news", modelName(a.model), modelName(a.modelInUse)), color = MUTED)
            if (key) for ((name, v) in useOf(a)) Line(name, v, style = Type.small, strong = Type.smallBold)
            else Say(tr("Headlines are sorted by simple rules on this phone. With a free Gemini key they are read in full."), color = MUTED)
        }
    }
}

/** Has the news read again. It turns while that is going on. */
@Composable
private fun Again(busy: Boolean, act: () -> Unit) {
    val turn = remember { Animatable(0f) }
    LaunchedEffect(busy) { if (busy && !Motion.calm) while (true) { turn.snapTo(0f); turn.animateTo(360f, tween(1100, easing = LinearEasing)) } else if (turn.value > 0f) { turn.animateTo(360f, tween(300)); turn.snapTo(0f) } }
    Round("again", tr(if (busy) "Reading the news" else "Read the news again"), Modifier.graphicsLayer { rotationZ = turn.value }, size = 38.dp) { if (!busy) act() }
}

private fun useOf(a: AiStatus) = listOf(
    tr("Requests since the start") to if (a.failed > 0) tr("{0}, {1} failed", number(a.requests.toDouble(), 0), a.failed) else tr("{0}, none failed", number(a.requests.toDouble(), 0)),
    tr("Tokens used") to number(a.tokens.toDouble(), 0),
)

@Composable
fun GeminiPanel(stage: Stage, d: ArenaState, modifier: Modifier = Modifier) {
    val a = d.ai
    val key = stage.hasKey
    val trouble = if (key) troubleWith(d) else ""
    Column(modifier.pane(Panes.panel, 28.dp).padding(18.dp), Arrangement.spacedBy(12.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
            Say("Gemini", Type.h2, lines = 1)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Dot(if (trouble.isNotEmpty()) DOWN else if (a.online) UP else Color.White.copy(alpha = 0.5f))
                Say(tr(if (a.online) "Connected" else if (key) "Not connected" else "No key"))
            }
        }
        if (trouble.isNotEmpty()) Say(trouble, color = WARN)
        else if (a.online && a.modelInUse != a.model) Say(tr("{0} takes no more requests for now, so {1} reads the news", modelName(a.model), modelName(a.modelInUse)), color = MUTED)
        if (key) for ((name, v) in listOf(tr("Model") to modelName(a.modelInUse)) + useOf(a)) Line(name, v)
        if (!key) Say(tr("Headlines are sorted by simple rules on this phone. With a free Gemini key they are read in full."), color = MUTED)
        if (key) Button(tr(if (a.reading) "Reading the news" else "Read the news again"), Modifier.fillMaxWidth(), Kind.MAIN, enabled = !a.reading) { stage.refreshNews() }
        else Button(tr("Add a key"), Modifier.fillMaxWidth(), Kind.MAIN) { stage.open(Over.SETTINGS) }
    }
}

/** How much a story leans, in a colour. */
fun leanTone(v: Double) = tone(if (abs(v) > 0.1) v else 0.0)
