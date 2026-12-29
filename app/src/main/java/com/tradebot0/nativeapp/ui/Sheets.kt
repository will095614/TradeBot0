package com.tradebot0.nativeapp.ui

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.BuildConfig
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.intelligence.GEMINI_MODELS
import com.tradebot0.nativeapp.intelligence.LANGUAGES
import kotlin.math.roundToInt

/* What comes up over the arena: a seat in detail, settings, evolution, commands and questions. */

private const val ISSUES = "https://github.com/will095614/TradeBot0/issues"

@Composable
fun rememberBrowser(): (String) -> Unit {
    val context = LocalContext.current
    return { url -> try { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: android.content.ActivityNotFoundException) { } }
}

@Composable
private fun Title(text: String, close: () -> Unit) = Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) { Say(text, Type.h1); Round("close", tr("Close"), size = 40.dp, act = close) }

// --- A seat ------------------------------------------------------------------------------------

/** A seat: who it is and how it does, and below that what it holds, its settings and its trades. low: both side by side. */
@Composable
fun SeatDetails(stage: Stage, d: ArenaState, low: Boolean = false) {
    val row = d.seat(stage.seat)
    val field = d.field(stage.look.compete)
    val you = row.id == YOU
    @Composable
    fun close() = Round("close", tr("Close"), size = 40.dp) { stage.dismiss(Over.SEAT) }
    @Composable
    fun seats(modifier: Modifier) = Row(modifier.sideways(), Arrangement.spacedBy(2.dp)) {
        for (id in d.bots.sortedByDescending { it.equity }.map { it.id } + if (stage.locked) emptyList() else listOf(YOU)) {
            Box(Modifier.tap(nameOf(id)) { stage.seat = id }.semantics { selected = id == row.id }.clip(RoundedCornerShape(50)).then(if (id == row.id) Modifier.background(Color.White.copy(alpha = 0.2f)).lit(60.dp) else Modifier).padding(6.dp)) { Bead(id, if (low) 28.dp else 30.dp) }
        }
    }
    @Composable
    fun card(modifier: Modifier) = Box(modifier.clip(RoundedCornerShape(24.dp)).background(WELL)) {
        EquityLine(row, Modifier.align(Alignment.BottomCenter).fillMaxWidth().fillMaxHeight(0.44f), 0.24f, 2.2.dp)
        Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) { Say(titleOf(row.id), Type.h1, lines = 1); Digits(percent(row.roiPct), Type.h1, color = tone(row.roiPct)) }
            Digits("$" + number(row.equity), Type.price.size(33.sp, 40.sp))
            val place = placeOf(row.id, field)
            Say(if (place.isEmpty()) lever(row.leverage) else tr("{0} of {1}, {2}", place, field.size, lever(row.leverage)), Type.small, color = MUTED)
        }
    }
    @Composable
    fun facts(modifier: Modifier) {
        val trades = d.fills.filter { it.seat == row.id }
        val genes = if (you) houseRules() else row.settings.mapNotNull { (key, v) -> geneWords(key, v) }
        LazyColumn(modifier.fading(), contentPadding = PaddingValues(bottom = 28.dp)) {
            val facts = listOf(
                tr("Position") to (if (row.side != 0) holds(row) else tr("None")), tr("Open result") to if (row.side != 0) dollars(row.unrealized) else tr("None"),
                tr("Trades won") to if (row.closedTrades > 0) number(row.winRatePct, 0) + "%" else tr("None yet"), tr("Worst drop") to number(row.maxDdPct, 1) + "%", tr("Sharpe") to if (row.closedTrades > 0) number(row.sharpe) else tr("None yet"),
            )
            items(facts.chunked(3)) { line ->
                Row(Modifier.padding(bottom = 12.dp)) {
                    line.forEachIndexed { i, (name, v) -> Column(Modifier.weight(if (i == 0) 1.35f else 1f)) { Say(name, Type.small, color = MUTED, lines = 1); Say(v, Type.h2, lines = 1) } }
                    if (line.size < 3) Spacer(Modifier.weight(1f))
                }
            }
            if (you) stage.gap(field)?.let { item { Say(it, Type.h3, Modifier.padding(bottom = 8.dp)) } }
            row.order?.let { o -> item { Say(tr(if (o.side > 0) "Fills when the price falls to {0}" else "Fills when the price rises to {0}", number(o.price)), modifier = Modifier.padding(bottom = 8.dp), color = MUTED) } }
            item { Say(if (you) tr("Your limits, same as the bots") else tr("Settings, generation {0}", row.generation), Type.h3, Modifier.padding(top = 6.dp, bottom = 4.dp)) }
            items(genes) { (name, v) -> Rule(); Line(name, v, Modifier.padding(vertical = 8.dp)) }
            item { Say(tr("Trades"), Type.h3, Modifier.padding(top = 16.dp, bottom = 4.dp)) }
            if (trades.isEmpty()) item { Say(tr("No trades yet."), modifier = Modifier.padding(vertical = 8.dp), color = MUTED) }
            items(trades, { it.seq }) { f ->
                val w = fillWords(f)
                Rule()
                Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
                    Say(f.time, color = MUTED)
                    Column(Modifier.weight(1f)) { Say(w.act, Type.bold); Say(w.why, Type.small, color = MUTED) }
                    Column(horizontalAlignment = Alignment.End) { Say(w.result, Type.bold, color = tone(w.tone)); Say(number(f.price), Type.small, color = MUTED) }
                }
            }
        }
    }
    if (low) Row(Modifier.fillMaxSize().padding(horizontal = 16.dp).padding(top = 12.dp), Arrangement.spacedBy(18.dp)) {
        Column(Modifier.weight(0.9f).padding(bottom = 14.dp), Arrangement.spacedBy(10.dp)) { seats(Modifier); card(Modifier.fillMaxWidth().weight(1f)) }
        facts(Modifier.weight(1f).fillMaxHeight().padding(top = 6.dp))
        close()
    } else Column(Modifier.fillMaxSize().padding(horizontal = 18.dp).padding(top = 14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) { seats(Modifier.weight(1f).padding(end = 8.dp)); close() }
        card(Modifier.padding(top = 12.dp).fillMaxWidth().height(158.dp))
        facts(Modifier.weight(1f).padding(top = 14.dp))
    }
}

// --- Evolution ---------------------------------------------------------------------------------------

/** low: what is set, and beside it what came of it. */
@Composable
fun EvolutionSheet(stage: Stage, d: ArenaState, low: Boolean = false) {
    val e = d.evolution
    @Composable
    fun automatic() = Row(horizontalArrangement = Arrangement.spacedBy(14.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Say(tr("Evolve automatically"), Type.h3); Say(tr("Each bot tests small changes on past prices and keeps only what holds up"), color = MUTED) }
        Toggle(tr("Evolve automatically"), e.enabled) { stage.toggleAutoEvolve() }
    }
    @Composable
    fun every() = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Say(tr("Every"))
        Choice(tr("Every"), e.everySec, listOf(1, 2, 4, 6, 12, 24).map { it * 3600 to tr("{0} h#every", it) }, Modifier.fillMaxWidth(), style = Type.smallBold) { stage.evolveEvery(it) }
        if (e.enabled) Say(if (e.nextTrades == 1) tr("Or earlier, after 1 more closed trade") else tr("Or earlier, after {0} more closed trades", e.nextTrades), Type.small, color = MUTED)
    }
    @Composable
    fun now() = Button(tr(if (e.running) "Testing small changes" else "Evolve now"), Modifier.fillMaxWidth(), Kind.MAIN, enabled = !e.running, high = if (low) 46.dp else 50.dp) { stage.evolveNow() }
    @Composable
    fun past(modifier: Modifier) = Column(modifier) {
        Say(tr("Recent generations"), Type.h3)
        if (e.events.isEmpty()) Say(tr("None yet in this session."), Type.body, Modifier.padding(top = 6.dp, bottom = 20.dp), color = MUTED)
        else LazyColumn(Modifier.fading(), contentPadding = PaddingValues(bottom = 24.dp)) {
            items(e.events.reversed(), { it.ts }) { past ->
                Rule()
                Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
                    Say(past.toGen.toString(), Type.h2, Modifier.width(30.dp)); Say(heard(past.summary), modifier = Modifier.weight(1f)); Say(ago(past.ts), Type.small, color = MUTED)
                }
            }
        }
    }
    Column(Modifier.padding(horizontal = 20.dp).padding(top = if (low) 12.dp else 16.dp), Arrangement.spacedBy(if (low) 10.dp else 16.dp)) {
        Title(tr("Evolution")) { stage.dismiss(Over.EVOLUTION) }
        if (low) Row(Modifier.weight(1f, fill = false), Arrangement.spacedBy(24.dp)) {
            Column(Modifier.weight(1.15f).verticalScroll(rememberScrollState()).padding(bottom = 16.dp), Arrangement.spacedBy(14.dp)) { automatic(); every(); now() }
            past(Modifier.weight(1f))
        } else { automatic(); every(); now(); past(Modifier.weight(1f, fill = false)) }
    }
}

// --- Settings -------------------------------------------------------------------------------------------

/** One of several lines, of which one is chosen. */
@Composable
private fun Pick(name: String, note: String, on: Boolean, act: () -> Unit) = Row(
    Modifier.tap(act = act).semantics { selected = on }.fillMaxWidth().heightIn(min = 46.dp).clip(RoundedCornerShape(16.dp)).then(if (on) Modifier.background(Color.White.copy(alpha = 0.17f)).lit(16.dp) else Modifier).padding(horizontal = 14.dp),
    Arrangement.SpaceBetween, Alignment.CenterVertically,
) { Say(name, Type.bold); Say(note, color = MUTED) }

@Composable
private fun Entry(title: String, text: String, first: Boolean = false, end: @Composable () -> Unit) {
    if (!first) Rule()
    Row(Modifier.fillMaxWidth().padding(vertical = 13.dp), Arrangement.spacedBy(14.dp), Alignment.CenterVertically) { Column(Modifier.weight(1f)) { Say(title, Type.h3); Say(text, color = MUTED) }; end() }
}

private val LIT = listOf(Color(0xFF2A4153), Color(0xFF6E8F9C), Color(0xFF4B9AA3), Color(0xFF1A6070)) to Color(238, 170, 122)
private val UNLIT = listOf(Color(0xFF1A2A3C), Color(0xFF33485E), Color(0xFF2F5A88), Color(0xFF12304E)) to Color(120, 150, 205)

/** A background in small. The third changes from the one into the other. */
@Composable
private fun Sample(sky: String, modifier: Modifier) = Canvas(modifier) {
    fun landscape(look: Pair<List<Color>, Color>, from: Float) {
        val (c, sun) = look
        val at = Offset(from, 0f)
        val area = Size(size.width - from, size.height)
        drawRect(Brush.verticalGradient(0f to c[0], 0.52f to c[1], 0.53f to c[2], 1f to c[3]), at, area)
        drawRect(Brush.radialGradient(0f to sun.copy(alpha = 0.75f), 1f to Color.Transparent, center = Offset(size.width * 0.74f, size.height * 0.5f), radius = size.width * 0.5f), at, Size(area.width, size.height * 0.525f))
    }
    landscape(if (sky == "dark") UNLIT else LIT, 0f)
    if (sky == "auto") landscape(UNLIT, size.width / 2)
}

/** The background: by day, by night, or as the sun stands. */
@Composable
fun Skies(stage: Stage) {
    val today = remember { stage.daylight.today() }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((sky, name) in listOf("light" to "Light", "dark" to "Dark", "auto" to "Auto")) {
                val on = stage.look.sky == sky
                Column(Modifier.weight(1f).tap { stage.choose(stage.look.copy(sky = sky)) }.semantics { selected = on }.clip(RoundedCornerShape(18.dp)).background(WELL)
                    .then(if (on) Modifier.border(2.dp, ACCENT, RoundedCornerShape(18.dp)) else Modifier).padding(5.dp).padding(bottom = 7.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Sample(sky, Modifier.fillMaxWidth().height(70.dp).clip(RoundedCornerShape(14.dp)))
                    Say(tr(name), Type.h3, Modifier.padding(top = 7.dp))
                }
            }
        }
        val auto = (if (today.city.isEmpty()) tr("Auto follows the time zone set on your phone") else tr("Auto follows the sun over {0}, the city of your phone’s time zone", heard(today.city))) +
            if (today.rise.isEmpty() || today.set.isEmpty()) "" else "\n" + tr("Sunrise\u00a0{0}, sunset\u00a0{1}", today.rise, today.set)
        val notes = mapOf("light" to tr("For a lit room"), "dark" to tr("Easier on the eyes at night"), "auto" to auto)
        OneOf(notes.getValue(stage.look.sky), notes.values.toList(), Type.small, color = MUTED)
    }
}

@Composable
fun SettingsSheet(stage: Stage, d: ArenaState) {
    var tab by rememberSaveable { mutableStateOf("ai") }
    var doc by rememberSaveable { mutableStateOf<Pair<String, String>?>(null) }
    if (doc != null && stage.over == Over.SETTINGS) BackHandler { doc = null } // back leaves the document, not the settings
    Column(Modifier.fillMaxSize().padding(horizontal = 18.dp).padding(top = 14.dp)) {
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
            Say(tr("Settings"), Type.h1, Modifier.weight(1f))
            Round("power", tr("Save and exit"), size = 40.dp, color = CAREFUL) { stage.ask(Question.EXIT) } // the navigation next to it leads away, so nothing has to close it
        }
        Row(Modifier.padding(top = 10.dp, bottom = 14.dp).sideways(), Arrangement.spacedBy(2.dp)) {
            for ((key, name) in listOf("ai" to "Gemini", "look" to tr("Appearance"), "language" to tr("Language"), "data" to tr("Data and legal"))) Chip(name, tab == key) { tab = key; doc = null }
        }
        Swap(tab to doc, Modifier.weight(1f)) { (shown, text) ->
            Column(Modifier.fillMaxSize().upward(rememberSaveable(shown, text?.first, saver = androidx.compose.foundation.ScrollState.Saver) { androidx.compose.foundation.ScrollState(0) }).padding(bottom = 30.dp), Arrangement.spacedBy(14.dp)) {
                if (text != null) Document(text) { doc = null } else when (shown) {
                    "ai" -> AiSettings(stage, d)
                    "look" -> { Say(tr("Background"), Type.h3); Skies(stage) }
                    "language" -> {
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            for ((id, name) in LANGUAGES) {
                                val note = tr(when (id) { "en" -> "Default#language"; "zh-Hant" -> "Traditional Chinese"; else -> "Simplified Chinese" })
                                Pick(name, note.takeIf { it != name } ?: "", stage.look.language == id) { stage.talk(id) }
                            }
                        }
                        Say(tr("With a Gemini key, headlines and articles follow too. Without one, headlines stay in English."), color = MUTED)
                    }
                    else -> DataSettings(stage) { doc = it }
                }
            }
        }
    }
}

@Composable
private fun ColumnScope.AiSettings(stage: Stage, d: ArenaState) {
    KeySettings(stage, d)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Say(tr("Model"), Type.h3, Modifier.padding(bottom = 4.dp))
        for ((id, name, note) in GEMINI_MODELS) Pick(name, tr(note), stage.model == id) { stage.useModel(id) }
        Say(tr("When its free requests run out, {0} takes over", GEMINI_MODELS.last().second), Type.small, Modifier.padding(horizontal = 14.dp), color = MUTED)
    }
    Entry(tr("Load articles ahead of time"), tr("Opens faster, uses more of your Gemini quota")) { Toggle(tr("Load articles ahead of time"), stage.preload) { stage.loadAhead(!stage.preload) } }
}

@Composable
private fun ColumnScope.DataSettings(stage: Stage, open: (Pair<String, String>) -> Unit) {
    val browse = rememberBrowser()
    Column {
        Entry(tr("Reset portfolios"), tr("Back to $100,000 each. Keeps evolved settings and history"), true) { Button(tr("Reset"), high = 42.dp) { stage.ask(Question.RESET) } }
        Entry(tr("Delete all local data"), tr("Key, settings, portfolios, history and saved news")) { Button(tr("Delete all"), high = 42.dp, color = CAREFUL) { stage.ask(Question.WIPE) } }
        Rule()
        for ((file, name) in listOf("PRIVACY" to "Privacy policy", "TERMS" to "Terms", "LICENSES" to "Licenses")) Button(tr(name), Modifier, Kind.PLAIN, Type.bold, high = 42.dp, end = "right") { open(name to stage.document(file)) }
        Button(tr("Report a problem"), Modifier, Kind.PLAIN, Type.bold, high = 42.dp, end = "link") { browse(ISSUES) }
        Say(tr("Version {0}", BuildConfig.VERSION_NAME), Type.small, Modifier.padding(start = 18.dp, top = 8.dp), color = MUTED)
    }
}

/** Terms, privacy policy and licences: the Markdown they use, as text. */
@Composable
fun Document(doc: Pair<String, String>, back: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) { Round("back", tr("Back"), size = 40.dp, act = back); Say(tr(doc.first), Type.h1) }
    val blocks = remember(doc) { doc.second.replace("\r", "").split(Regex("\n{2,}")).flatMap { block -> if (block.trimStart().startsWith("|") || Regex("(?m)^\\s*[-*#]").containsMatchIn(block)) block.lines() else listOf(block.replace("  \n", "\u2028").replace('\n', ' ').replace('\u2028', '\n')) }.filter { it.isNotBlank() && !Regex("[\\s|:-]+").matches(it) } }
    for (line in blocks) {
        val head = Regex("^(#{1,6})\\s+(.*)").find(line)
        val item = Regex("^\\s*[-*]\\s+(.*)").find(line)
        when {
            head != null -> Rich(inline(head.groupValues[2]), if (head.groupValues[1].length < 3) Type.h2 else Type.h3)
            item != null -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Say("•"); Rich(inline(item.groupValues[1]), Type.body) }
            else -> Rich(inline(if (line.trimStart().startsWith("|")) line.trim().trim('|').split('|').joinToString(" · ") { it.trim() } else line), Type.body)
        }
    }
}

@Composable
private fun Rich(text: AnnotatedString, style: androidx.compose.ui.text.TextStyle) = androidx.compose.foundation.text.BasicText(text, style = style)

private fun inline(text: String): AnnotatedString = buildAnnotatedString {
    var from = 0
    for (m in Regex("\\*\\*(.+?)\\*\\*|`([^`]+)`").findAll(text)) {
        append(text.substring(from, m.range.first))
        withStyle(SpanStyle(fontWeight = FontWeight(600))) { append(m.groupValues[1] + m.groupValues[2]) }
        from = m.range.last + 1
    }
    append(text.substring(from))
}

// --- Commands and questions --------------------------------------------------------------------------------

/** A search field as wide as its place. Once something stands in it, it makes way on the right for a button that empties it. */
@Composable
private fun Search(words: String, hint: String, change: (String) -> Unit) {
    val part = animateFloatAsState(if (words.isEmpty()) 0f else 1f, tween(if (Motion.calm) 0 else 320, easing = EASE), label = "empty")
    val there by remember { derivedStateOf { part.value > 0f } }
    Layout({
        Field(words, hint, icon = "find", change = change)
        if (there || words.isNotEmpty()) Round("close", tr("Clear the search")) { change("") }
    }) { parts, limits ->
        val button = parts.getOrNull(1)?.measure(Constraints())
        val room = (((button?.width ?: 0) + 8.dp.roundToPx()) * part.value).roundToInt()
        val field = parts[0].measure(Constraints.fixedWidth(limits.maxWidth - room))
        layout(limits.maxWidth, field.height) {
            field.place(0, 0)
            button?.placeWithLayer(limits.maxWidth - button.width, (field.height - button.height) / 2) { alpha = part.value; scaleX = 0.6f + 0.4f * part.value; scaleY = scaleX }
        }
    }
}

/** Everything the app can do, by name. What was found last stands above it. */
@Composable
fun Finder(stage: Stage, low: Boolean = false) {
    var words by rememberSaveable { mutableStateOf("") }
    val look = stage.look
    /** stays: it opens something over this page, which is there again when that is closed. */
    class Command(val id: String, val name: String, val stays: Boolean = false, val act: () -> Unit)
    val commands = listOf(
        Command("trade", "Trade") { stage.newOrder() }, Command("pause", "Pause or resume quotes") { stage.togglePause() }, Command("evolution", "Evolution", true) { stage.open(Over.EVOLUTION) },
        if (look.compete) Command("rank", "Leave the ranking") { stage.rank(false) } else if (stage.locked) Command("rank", "Compete with the bots") { stage.join() } else Command("rank", "Enter the ranking") { stage.rank(true) },
        Command("arena", "Go to Arena") { stage.visit(false) }, Command("news", "Go to News") { stage.visit(true) },
        Command("fit", if (look.fitOrders) "Focus on the candles" else "Fit every order on the chart") { stage.choose(stage.look.copy(fitOrders = !stage.look.fitOrders)) },
        Command("alone", "Show only the chart") { stage.alone() }, Command("reset", "Reset portfolios", true) { stage.ask(Question.RESET) }, Command("settings", "Settings", true) { stage.open(Over.SETTINGS) }, Command("exit", "Save and exit", true) { stage.ask(Question.EXIT) },
    )
    fun run(c: Command) { stage.found(c.id); if (!c.stays) stage.dismiss(Over.FIND); c.act() }
    val found = commands.filter { c -> "${tr(c.name)} ${c.name}".contains(words.trim(), ignoreCase = true) }
    Column(Modifier.fillMaxSize().padding(horizontal = 14.dp).padding(top = 14.dp)) {
        Search(words, tr("Find a command")) { words = it }
        // Its place is always there, so nothing below it moves when the first one comes.
        val recent = stage.recent.mapNotNull { id -> commands.firstOrNull { it.id == id } }
        // On its side the keyboard leaves room for two lines: while something is typed, they belong to what was found.
        val ms = if (Motion.calm) 0 else 320
        AnimatedVisibility(!low || words.isEmpty(), enter = expandVertically(tween(ms, easing = EASE)) + fadeIn(tween(ms)), exit = shrinkVertically(tween(ms, easing = EASE)) + fadeOut(tween(ms / 2))) {
            Column {
                Row(Modifier.fillMaxWidth().padding(start = 14.dp, top = if (low) 8.dp else 14.dp).height(30.dp), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                    Say(tr("Recent searches"), Type.smallBold, color = MUTED, lines = 1)
                    if (recent.isNotEmpty()) Button(tr("Clear"), kind = Kind.PLAIN, high = 30.dp, style = Type.smallBold, pad = 12.dp) { stage.forget() }
                }
                Row(Modifier.fillMaxWidth().padding(top = 2.dp, bottom = if (low) 6.dp else 12.dp).height(38.dp).then(if (recent.isEmpty()) Modifier else Modifier.sideways()), Arrangement.spacedBy(7.dp), Alignment.CenterVertically) {
                    if (recent.isEmpty()) Say(tr("What you choose here can be found again in this place."), Type.body, Modifier.padding(horizontal = 14.dp), color = MUTED, lines = 1)
                    for (c in recent) Button(tr(c.name), high = 36.dp, style = Type.bold, pad = 14.dp) { run(c) }
                }
                Rule()
            }
        }
        Column(Modifier.weight(1f).upward().padding(top = 6.dp, bottom = 14.dp)) {
            for (line in found.chunked(if (low) 2 else 1)) Row {
                for (c in line) Box(Modifier.weight(1f).tap { run(c) }.height(if (low) 42.dp else 46.dp).padding(horizontal = 14.dp), Alignment.CenterStart) { Say(tr(c.name), Type.h3, lines = 1) }
                if (low && line.size == 1) Spacer(Modifier.weight(1f))
            }
            if (found.isEmpty()) Say(tr("No command matches."), Type.body, Modifier.padding(14.dp), color = MUTED)
        }
    }
}

/** A question with up to three answers. main: the safe one, other: the one that costs something. */
@Composable
fun Ask(stage: Stage, question: Question?) {
    class Answer(val name: String, val act: () -> Unit)
    class Text(val title: String, val text: String, val main: Answer? = null, val other: Answer? = null, val last: Answer? = null)
    val dismiss = { stage.dismiss(Over.ASK) }
    val q = when (question) {
        null -> Text("The connection is gone", tr("Trading is paused. No bot opens or closes anything, and it goes on by itself as soon as prices are back."), null, Answer("Close TradeBot0") { stage.ask(Question.EXIT) })
        Question.EXIT -> Text("Close TradeBot0?", tr("Save now and all six seats continue from here next time."), Answer("Save and close") { stage.close(true) }, Answer("Close without saving") { stage.close(false) }, Answer("Keep running", dismiss))
        Question.RESET -> Text("Reset all portfolios?", tr("You and the five bots go back to $100,000 and open positions close. Evolved settings, trade history and preferences stay."), Answer("Keep trading", dismiss), Answer("Reset portfolios") { stage.resetAll() })
        Question.WIPE -> Text("Delete all local data?", tr("Your Gemini key, preferences, all six portfolios, the trade history and saved news leave this phone. This cannot be undone."), Answer("Keep my data", dismiss), Answer("Delete everything") { stage.wipeAll() })
        Question.WIPING -> Text("Deleting your data", tr("This takes a few seconds."))
        Question.WIPED -> Text("Everything was deleted", stage.wiped, Answer("Set up again") { stage.setUpAgain() })
        Question.KEPT -> Text("Not everything was deleted", stage.wiped, Answer("Try again") { stage.wipeAll() }, Answer("Close", dismiss))
        Question.UNKEY -> Text("Remove the API key?", tr("The bots stop reading the news until you add a key again. Everything else stays."), Answer("Keep the key", dismiss), Answer("Remove key") { stage.removeKey() })
    }
    Column(Modifier.padding(horizontal = 20.dp).padding(top = 24.dp, bottom = 18.dp), Arrangement.spacedBy(8.dp)) {
        Say(tr(q.title), Type.h1.size(22.sp, 28.sp), Modifier.padding(horizontal = 6.dp))
        Say(q.text, Type.body.size(16.sp, 24.sp), Modifier.padding(horizontal = 6.dp).padding(bottom = 10.dp), color = MUTED)
        q.main?.let { Button(tr(it.name), Modifier.fillMaxWidth(), Kind.MAIN, high = 50.dp, act = it.act) }
        q.other?.let { Button(tr(it.name), Modifier.fillMaxWidth(), high = 50.dp, color = DOWN, act = it.act) }
        q.last?.let { Button(tr(it.name), Modifier.fillMaxWidth(), Kind.PLAIN, high = 44.dp, act = it.act) }
    }
}
