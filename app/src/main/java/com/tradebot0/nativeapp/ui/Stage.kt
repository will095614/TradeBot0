package com.tradebot0.nativeapp.ui

import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.neverEqualPolicy
import androidx.compose.runtime.setValue
import androidx.compose.ui.geometry.Rect
import com.tradebot0.nativeapp.arena.HandOrder
import com.tradebot0.nativeapp.arena.YOU
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.data.HandAction
import com.tradebot0.nativeapp.data.Http
import com.tradebot0.nativeapp.data.LiveEngine
import com.tradebot0.nativeapp.data.OkHttp
import com.tradebot0.nativeapp.data.SeatView
import com.tradebot0.nativeapp.data.SqliteStorage
import com.tradebot0.nativeapp.intelligence.GeminiClient
import com.tradebot0.nativeapp.intelligence.Look
import com.tradebot0.nativeapp.intelligence.NewsCollector
import com.tradebot0.nativeapp.intelligence.Settings
import java.io.IOException
import java.util.Locale
import java.util.concurrent.Executors
import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.round

/** What the user sees right now: the way in (language, key, look, start) or the arena. */
enum class Page { LANGUAGE, KEY, LOOK, START, ARENA }

/**
 * What has the screen to itself; everything else is outside, each part over its nearest side.
 * NONE: the arena with all its parts. ALONE: the chart. RUSH and CLASH: the user joins the bots. ORDER: the chart with the
 * order below it. SENT: the order is on its way. HOME: the chart goes back to its place, and then the other parts do.
 */
enum class Scene { NONE, ALONE, RUSH, CLASH, ORDER, SENT, HOME }

/** What lies over the arena. PANEL: the market, or the direction next to the news. */
enum class Over {
    NONE, SEAT, SETTINGS, EVOLUTION, FIND, PANEL, ASK, OFFLINE;

    /** Reached from the navigation, which stays in place next to it. */
    val isPage: Boolean get() = this == FIND || this == SETTINGS
}

enum class Question { EXIT, RESET, WIPE, WIPING, WIPED, KEPT, UNKEY }

/**
 * An order as it is being written. side: the way that is looked at, 0 before the user looked at one. limit: 0 at the price of
 * the market. share: of the equity, in percent; 0 when a size was typed. stop, target: how far away, in percent; the prices
 * themselves for an open position (held). 0: none.
 */
data class Ticket(val side: Int = 0, val limit: Double = 0.0, val share: Int = 25, val qty: Double = 0.0, val leverage: Int = 2, val stop: Double = 0.5, val target: Double = 1.0, val part: Int = 100, val held: Int = 0)

/** What the order comes to if it goes this way. wrong: what speaks against it, in the words the engine would use. */
class Reckoning(val t: Ticket, val way: Int, val entry: Double, val qty: Double, val value: Double, val stop: Double, val target: Double, val wrong: String) {
    fun result(at: Double) = (at - entry) * qty * way - (entry + at) * qty * FEE
}

/** A full article, as far as it is there. ahead: loaded in the background, so a failure stays silent. seconds: how long it has been waited for. */
data class Article(val state: State = State.LOADING, val text: String = "", val share: Int = 0, val reason: String = "", val ahead: Boolean = false, val seconds: Int = 0) { enum class State { LOADING, READY, FAILED } }

class Toast(val seat: String, val title: String, val text: String)

/** What was said about a key. */
class KeySaid(val state: State, val text: String) { enum class State { PLAIN, CHECKING, GOOD, BAD } }

private const val LONGEST_START_MS = 15000L

/** The language that is chosen already when the first start begins: that of the phone, or else English. */
fun languageOf(phone: Locale): String =
    if (phone.language != "zh") "en" else if (phone.script == "Hant" || phone.script.isEmpty() && phone.country in setOf("TW", "HK", "MO")) "zh-Hant" else "zh-Hans"

/** What the user chose, the newest state of the engine, and everything the user can do. Main thread only; slow work goes to [slow]. */
class Stage(private val context: Context, private val leave: () -> Unit) {
    val settings = Settings(context)
    private val http: Http = OkHttp()
    private val main = Handler(Looper.getMainLooper())
    private val slow = Executors.newCachedThreadPool()
    val daylight = Daylight(asset("zones.txt"))
    lateinit var chart: Chart
    val flights = Flights(this)

    var fast by mutableStateOf(60f) // so many pictures a second the display can show

    // What the user chose
    var page by mutableStateOf(Page.START)
    var place by mutableStateOf(Place())
        private set
    val news: Boolean get() = place.news
    val story: String? get() = place.story
    val pile: Pile get() = place.pile
    val over: Over get() = place.pile.top
    var beside = false // a story stands next to the list of the news
    var from by mutableStateOf<Rect?>(null) // what turned into the part that lies over the arena
        private set
    var question by mutableStateOf(Question.EXIT)
        private set
    var scene by mutableStateOf(Scene.NONE)
        private set
    var seat by mutableStateOf("comp_agg")
    var look by mutableStateOf(settings.look)
        private set
    var ticket by mutableStateOf<Ticket?>(null)
    var first by mutableStateOf(false) // the order is the one that takes the user into the ranking
        private set
    var won by mutableStateOf(false)
        private set
    var said by mutableStateOf("") // why the order was not taken
        private set
    var busy by mutableStateOf("")
        private set
    var dragging by mutableStateOf("")
    val articles = mutableStateMapOf<String, Article>()
    var toast by mutableStateOf<Toast?>(null)
        private set
    private val waitingToasts = ArrayList<Toast>()

    // The engine
    var arena by mutableStateOf<ArenaState?>(null, neverEqualPolicy())
        private set
    var offlineFor by mutableStateOf(0) // seconds without a price
        private set
    private lateinit var client: GeminiClient
    private lateinit var engine: LiveEngine
    private val before = settings.look
    private var announced: Long? = null
    private var starting = false

    // The start
    var progress by mutableStateOf(0)
        private set
    var step by mutableStateOf("Connecting to live prices")
        private set

    // The key
    var hasKey by mutableStateOf(settings.hasKey)
        private set
    var model by mutableStateOf(settings.model)
        private set
    var preload by mutableStateOf(settings.preloadArticles)
        private set
    var keySaid by mutableStateOf<KeySaid?>(null)

    val offline: Boolean get() = offlineFor > 3
    val night: Float get() = when (look.sky) { "light" -> 0f; "dark" -> 1f; else -> daylight.night() }

    init {
        Words.load(asset("words.txt"))
        if (!settings.isSetUp) choose(Look(language = languageOf(context.resources.configuration.locales[0]))) // also after a first start that was not finished
        Words.speak(look.language)
        newEngine()
        if (java.io.File(context.filesDir, "chaquopy").exists()) beside(::clearFiles) // the first start after an update from version 2
        if (settings.isSetUp) begin() else page = Page.LANGUAGE
    }

    fun asset(name: String): String = context.assets.open(name).use { it.readBytes().toString(Charsets.UTF_8) }

    /** The privacy policy, the terms or the licences, as they ship with the app, in the language in use if they are there. */
    fun document(name: String): String = try { asset("legal/$name.${look.language}.md") } catch (_: IOException) { asset("legal/$name.md") }

    /** Does slow work beside the screen, and then the rest on it. */
    private fun <T> beside(work: () -> T, then: (T) -> Unit = {}) { slow.execute { val result = work(); main.post { then(result) } } }

    private val cues = ArrayList<Runnable>()
    private fun cue(ms: Int, act: () -> Unit) { Runnable(act).also { cues += it; main.postDelayed(it, if (Motion.calm) 0L else ms.toLong()) } }

    // --- The engine ---------------------------------------------------------------------------------------

    private fun newEngine() {
        client = GeminiClient(http, settings.readKey(), settings.model)
        engine = LiveEngine(SqliteStorage(context), http, client, NewsCollector(http)) { state -> main.post { accept(state) } }
        engine.speak(look.language)
    }

    /** Takes over a new state of the engine, once a second and after everything the user does. */
    private fun accept(state: ArenaState) {
        val d = arena
        arena = state
        Motion.refresh()
        if (page != Page.ARENA) return
        announce(state)
        readAhead(state)
        if (state.online || state.paused) { offlineFor = 0; if (Over.OFFLINE in pile) place = place.without(Over.OFFLINE) }
        val t = ticket
        if (scene == Scene.ORDER && busy != "place" && t != null && t.held != state.you.side) { if (t.held != 0) back() else ticket = ticketNow() } // the position ended by itself, or a waiting order became one
        if (state.bootstrapped && !state.trading && !starting) { starting = true; beside({ engine.startTrading() }) { starting = false } }
        if (d != null && d.evolution.running && !state.evolution.running && state.generation > d.generation) state.evolution.events.lastOrNull()?.let { say("comp_agg", tr("Generation {0}", state.generation), heard(it.summary)) }
    }

    private val watch = object : Runnable {
        override fun run() {
            main.postDelayed(this, 1000)
            val d = arena ?: return
            if (page == Page.ARENA && !d.online && !d.paused) {
                offlineFor++
                if (offline && over == Over.NONE) { if (staged) scene(Scene.NONE); place = place.with(Over.OFFLINE) }
            }
        }
    }

    /** The start: how far the app is, from what the engine reports. */
    private fun begin() {
        page = Page.START
        progress = max(progress, 4)
        engine.start()
        main.removeCallbacks(watch)
        main.postDelayed(watch, 1000)
        val began = Motion.now()
        val check = object : Runnable {
            override fun run() {
                val d = arena
                val online = d != null && d.quote.price > 0
                val ready = d != null && d.bootstrapped && (online || Motion.now() - began > LONGEST_START_MS)
                val (goal, now) = if (ready) 100 to "Bringing back your six seats" else if (online) 82 to "Reading 95 days of prices" else 34 to "Connecting to live prices"
                step = now
                progress = minOf(goal, progress + if (goal == 100) 9 else 2).coerceAtLeast(progress)
                if (progress < 100) main.postDelayed(this, 60) else main.postDelayed({ page = Page.ARENA; arena?.let(::accept) }, if (Motion.calm) 0 else 420)
            }
        }
        main.post(check)
    }

    private var asleep = false

    fun sleep() {
        if (asleep) return
        asleep = true
        Motion.rest()
        main.removeCallbacks(watch)
        beside({ engine.sleep() })
    }

    fun wake() {
        if (!asleep) return
        asleep = false
        offlineFor = 0
        beside({ engine.wake() })
        if (page == Page.ARENA || page == Page.START) main.postDelayed(watch, 1000)
        Motion.refresh()
    }

    /** The window is gone without a word: the session goes on from here next time. */
    fun end() {
        if (busy == "close") return
        busy = "close"
        main.removeCallbacksAndMessages(null)
        slow.execute { engine.stop(save = true) }
    }

    /** Ends the app. Without saving, the session this start began with is put back, and whether the user has joined the bots. */
    fun close(save: Boolean) {
        if (busy == "close") return
        busy = "close"
        main.removeCallbacks(watch)
        cues.forEach(main::removeCallbacks)
        if (!save) choose(look.copy(compete = before.compete, seated = before.seated))
        beside({
            engine.stop(save)
            if (!save) SqliteStorage(context).run { engine.launchSession()?.let(::saveSession) ?: clearSession(); close() }
        }) { leave() }
    }

    // --- What the user chose ----------------------------------------------------------------------------------

    fun choose(next: Look) {
        look = if (next.compete) next.copy(seated = true) else next
        settings.look = look
        Motion.refresh()
    }

    /** Another language: the news and Gemini go on in it, too. */
    fun talk(language: String) {
        if (language == look.language) return
        choose(look.copy(language = language))
        Words.speak(language)
        articles.clear()
        beside({ engine.speak(language) }) { if (news) story?.let { readArticle(it) } }
    }

    fun open(what: Over, grownFrom: Rect? = null) {
        if (scene != Scene.NONE) scene(Scene.NONE)
        from = grownFrom
        place = place.with(what)
    }

    /** A page from the navigation. */
    fun turnTo(what: Over) {
        if (scene != Scene.NONE) scene(Scene.NONE)
        from = null
        place = place.turned(what)
    }

    /** Where the seats are that a card can be opened from, by seat. The card folds back into the one it shows at the end. */
    var seats: Map<String, Rect> = flights.boxes
        private set

    /** The card of a seat. among: the list it is opened from, if not from the arena. */
    fun details(id: String, box: Rect?, among: Map<String, Rect> = flights.boxes) { seat = id; seats = among; open(Over.SEAT, box) }

    /** What was found last under Find, the newest first. */
    var recent by mutableStateOf(settings.recent)
        private set
    fun found(id: String) { recent = (listOf(id) + recent).distinct().take(RECENT); settings.recent = recent }
    fun forget() { recent = emptyList(); settings.recent = recent }

    fun ask(what: Question) { question = what; open(Over.ASK) }

    /** Closes what, and what it was opened from is there again. A second tap, while it is still fading, closes nothing else. */
    fun dismiss(what: Over = over) {
        if (what != over || over == Over.OFFLINE || over == Over.ASK && question in setOf(Question.WIPING, Question.WIPED)) return
        place = place.without(what)
        from = null
        if (Over.SETTINGS !in pile) keySaid = null
    }

    /** The arena or the news, from the navigation. */
    fun visit(toNews: Boolean) { place = place.visited(toNews); keySaid = null }

    /** The list of the news, from a link. */
    fun allNews() { place = place.allNews() }

    /** What the back button does. */
    fun goBack() {
        when {
            page != Page.ARENA -> when (page) { Page.KEY -> page = Page.LANGUAGE; Page.LOOK -> page = Page.KEY; else -> close(true) }
            over == Over.OFFLINE -> ask(Question.EXIT)
            over != Over.NONE -> dismiss()
            staged -> skip()
            scene == Scene.ALONE -> alone()
            scene != Scene.NONE -> back()
            else -> place.back(beside)?.let { place = it } ?: ask(Question.EXIT)
        }
    }

    fun togglePause() = beside({ engine.togglePause() })
    fun evolveNow() { place = place.cleared(); beside({ engine.evolveNow() }) }
    fun toggleAutoEvolve() = beside({ engine.toggleAutoEvolve() })
    fun evolveEvery(seconds: Int) = beside({ engine.evolveEvery(seconds) })
    fun refreshNews() = beside({ engine.refreshNews() })

    fun resetAll() {
        place = place.cleared()
        keySaid = null
        beside({ engine.resetAccounts() }) { announced = null }
    }

    /** Every trade there ever was, as a file where the user wants it. */
    fun export(target: android.net.Uri) = beside({
        try {
            val (text, count) = engine.journal()
            (context.contentResolver.openOutputStream(target, "wt") ?: throw IOException()).use { it.write(text.toByteArray()) }
            count
        } catch (_: Exception) { -1 }
    }) { count -> if (count >= 0) say(YOU, tr("{0} trades saved", count), "CSV") else say(YOU, tr("The trades could not be saved"), heard("TradeBot0 could not write there")) }

    // --- The first start, the key and the data ---------------------------------------------------------------------

    /** Has a key checked by Google and, if it works, stored. */
    fun saveKey(key: String) {
        if (key.isBlank() || busy.isNotEmpty()) return
        busy = "key"
        keySaid = KeySaid(KeySaid.State.CHECKING, tr("Asking Google whether it works"))
        beside({ client.check(key) ?: settings.writeKey(key) }) { wrong ->
            busy = ""
            keySaid = if (wrong == null) KeySaid(KeySaid.State.GOOD, tr("It works. TradeBot0 can read the news")) else KeySaid(KeySaid.State.BAD, heard(wrong))
            if (wrong != null) return@beside
            hasKey = true
            client.use(key = settings.readKey())
            client.online = true
            beside({ engine.publish(); if (page == Page.ARENA) engine.refreshNews() })
        }
    }

    /** Tries the saved key again. */
    fun testKey() {
        if (busy.isNotEmpty()) return
        busy = "key"
        keySaid = KeySaid(KeySaid.State.CHECKING, tr("Asking Google whether it works"))
        beside({ client.check(settings.readKey()).also { if (it == null) { client.online = true; engine.publish() } } }) { wrong ->
            busy = ""
            keySaid = if (wrong == null) KeySaid(KeySaid.State.GOOD, tr("It works. TradeBot0 can read the news")) else KeySaid(KeySaid.State.BAD, heard(wrong))
        }
    }

    fun removeKey() {
        val wrong = settings.writeKey("")
        hasKey = settings.hasKey
        if (wrong == null) client.use(key = "")
        beside({ engine.publish() })
        open(Over.SETTINGS)
        keySaid = if (wrong == null) KeySaid(KeySaid.State.PLAIN, heard("The key was removed")) else KeySaid(KeySaid.State.BAD, heard("The key could not be removed"))
    }

    fun finishSetup(at: Rect? = null) { keySaid = null; settings.finishSetup(); ring(at); begin() }

    /** Another step of the first start. at: the button that was pressed. */
    fun turn(next: Page, at: Rect? = null) { ring(at); page = next }

    /** Where light and a wave run out from over the sea, and since when. */
    class Ring(val x: Float, val y: Float, val began: Double)
    var ring: Ring? = null
        private set
    private fun ring(at: Rect?) { if (at != null && !Motion.calm) ring = Ring(at.center.x, at.center.y, Motion.now().toDouble()) }

    fun useModel(id: String) { settings.model = id; model = id; client.use(model = id); beside({ engine.publish() }) }
    fun loadAhead(on: Boolean) { settings.preloadArticles = on; preload = on }

    /** Deletes all files but the database and the settings, and tells what is still there. This version writes none; those before 3 left a whole Python behind, and a key and trades that only they could read. */
    private fun clearFiles(): List<String> {
        val left = ArrayList<String>()
        val old = context.dataDir.listFiles { f -> f.name.startsWith("app_") }.orEmpty().toList()
        for (dir in listOfNotNull(context.filesDir, context.cacheDir, context.externalCacheDir, context.getExternalFilesDir(null)) + old) dir.listFiles()?.forEach { if (!it.deleteRecursively() && it.exists()) left += it.name }
        java.io.File(context.dataDir, "shared_prefs").list().orEmpty().map { it.removeSuffix(".xml") }.filter { it != Settings.FILE }.forEach { context.deleteSharedPreferences(it) }
        return left
    }

    /** Deletes everything the app has saved and starts from zero, in the same language. */
    fun wipeAll() {
        question = Question.WIPING
        main.removeCallbacks(watch)
        val language = look.language
        beside({
            engine.stop(save = false)
            val left = ArrayList<String>()
            context.databaseList().filter { !it.endsWith("-journal") && !it.endsWith("-wal") && !it.endsWith("-shm") }.forEach { if (!context.deleteDatabase(it)) left += it }
            if (!settings.wipe()) left += "settings"
            left + clearFiles()
        }) { left ->
            hasKey = settings.hasKey
            wiped = if (left.isEmpty()) heard("All data and the API key are gone from this phone.") else heard("Could not delete: ${left.joinToString()}. Your saved API key may still be on this phone. Try again")
            question = if (left.isEmpty()) Question.WIPED else Question.KEPT
            look = Look(language = language)
        }
    }

    var wiped by mutableStateOf("")
        private set

    /** After everything was deleted: the first start again. */
    fun setUpAgain() {
        arena = null
        announced = null
        articles.clear()
        progress = 0
        model = settings.model
        preload = settings.preloadArticles
        recent = settings.recent
        place = Place()
        choose(look)
        newEngine()
        page = Page.LANGUAGE
    }

    // --- Messages ----------------------------------------------------------------------------------------------------

    fun say(seat: String, title: String, text: String) {
        waitingToasts += Toast(seat, title, text)
        if (toast == null && scene == Scene.NONE) nextToast()
    }

    private val turnToast = Runnable { nextToast() }
    private fun nextToast() {
        main.removeCallbacks(turnToast)
        toast = if (scene != Scene.NONE) null else waitingToasts.removeFirstOrNull()
        if (toast != null) main.postDelayed(turnToast, if (waitingToasts.isNotEmpty()) 2600 else 5200)
    }

    /** Every new trade is announced once. */
    private fun announce(d: ArenaState) {
        val top = d.fills.maxOfOrNull { it.seq } ?: 0
        val known = announced
        announced = max(top, known ?: 0)
        if (known == null) return
        d.fills.filter { it.seq > known }.take(3).reversed().forEach { f ->
            val w = fillWords(f)
            flights.follow(f)
            say(f.seat, w.told, if (f.isEntry) tr("At {0}. {1}", number(f.price), w.why) else tr("{0} at {1}. {2}", w.result, number(f.price), w.why))
        }
    }

    // --- Articles ------------------------------------------------------------------------------------------------------

    private var quietUntil = 0L

    fun showStory(id: String) { place = place.reading(id, beside); readArticle(id) }
    fun closeStory() { place = place.read() }

    /** Full articles are written by Gemini on request, and shown as far as they are written. */
    fun readArticle(id: String, ahead: Boolean = false) {
        val known = articles[id]
        if (known != null && (known.state != Article.State.FAILED || ahead)) { if (!ahead && known.ahead) articles[id] = known.copy(ahead = false); return }
        articles[id] = Article(ahead = ahead)
        val language = look.language
        val began = Motion.now()
        val grow = object : Runnable {
            override fun run() {
                val now = articles[id]?.takeIf { it.state == Article.State.LOADING && look.language == language } ?: return
                val draft = engine.news.draft(id)
                // When the light model takes over it begins again: what is there stays until there is more.
                articles[id] = now.copy(text = if (draft.text.length >= now.text.length) draft.text else now.text, share = max(now.share, draft.percent), seconds = ((Motion.now() - began) / 1000).toInt())
                main.postDelayed(this, ASK_MS)
            }
        }
        main.postDelayed(grow, ASK_MS)
        beside({ engine.news.article(id) }) { answer ->
            main.removeCallbacks(grow)
            val now = articles[id]
            if (now == null || look.language != language) return@beside
            articles[id] = if (answer.text != null) now.copy(state = Article.State.READY, text = answer.text, share = 100) else now.copy(state = Article.State.FAILED, text = "", reason = answer.reason)
            quietUntil = Motion.now() + max(answer.retrySec * 1000L, if (answer.text == null) 60_000L else AHEAD_MS)
        }
    }

    private fun readAhead(d: ArenaState) {
        if (!news || !preload || !d.ai.online || Motion.now() < quietUntil || articles.values.any { it.state == Article.State.LOADING }) return
        d.stories.take(AHEAD).firstOrNull { it.id !in articles }?.let { readArticle(it.id, true) } // not all of them: whoever reads one now needs the free requests more
    }

    // --- Scenes ----------------------------------------------------------------------------------------------------------

    val joining: Boolean get() = scene == Scene.RUSH || scene == Scene.CLASH
    val ordering: Boolean get() = scene == Scene.ORDER || scene == Scene.SENT
    val staged: Boolean get() = joining || scene == Scene.SENT || scene == Scene.HOME // plays by itself
    private var began = 0L
    var clashed = 0L // when the panes touched
        private set
    private var battled = false

    /** Whether the order grows out of the card of the user and shrinks back into it. Else it comes from below, and goes there. */
    var morphs by mutableStateOf(false)
        private set

    /** ms and shape: how long the chart takes to its new place, and how it moves. */
    private fun scene(next: Scene, ms: Int = 640, shape: (Float) -> Float = curve) {
        cues.forEach(main::removeCallbacks)
        cues.clear()
        began = Motion.now()
        if (ms > 0) chart.take(ms, shape)
        if (dragging.isNotEmpty()) chart.hold(false)
        dragging = ""
        scene = next
        if (next == Scene.NONE && toast == null) nextToast() // what happened meanwhile
    }

    /** The chart alone: every other part leaves over the nearest side. Afterwards the page is there again that was open before. */
    fun alone() {
        if (scene == Scene.ALONE) { scene(Scene.NONE); place = aloneFrom } else { aloneFrom = place.cleared(); place = Place(); scene(Scene.ALONE) }
    }
    private var aloneFrom = Place()

    /** The arena comes back. */
    private fun home(ms: Int = 900, wait: Int = 260, shape: (Float) -> Float = curve) {
        scene(Scene.HOME, ms, shape)
        ticket = null
        said = ""
        first = false
        won = false
        cue(wait) { scene(Scene.NONE, 0) }
    }

    /** Return: the order shrinks back into the card. */
    fun back() { morphs = true; home(1000, 440, swing) }

    /** A tap takes the short way. The second half of a double tap does not. */
    fun skip() {
        if (Motion.now() - began < 500) return
        if (joining) enter() else { flights.land(); home(640, 0) }
    }

    /** The seat of the user is covered until the user joins the bots for the first time. Later the ranking is only a tick: without it the seat, its position and its money stay as they are. */
    val locked: Boolean get() = !look.seated && arena.let { d -> d == null || d.you.side == 0 && d.you.order == null && d.you.closedTrades == 0 }

    /** Whether the user is ranked among the bots. */
    fun rank(on: Boolean) {
        choose(look.copy(compete = on, seated = true))
        say(YOU, tr(if (on) "You are in the ranking" else "You left the ranking"), tr("Your position and your money stay as they are"))
    }

    /**
     * Joining the bots. The first time since the start the arena leaves, and two panes of glass race toward each other. Where
     * they meet, light breaks out and a wave runs through the picture, all of it slower than life. Then the candles come from
     * the left and the order from below: the first trade is what takes the user into the ranking. Later the card simply grows
     * into the order, as Return shrinks it back.
     */
    fun join() {
        val d = arena ?: return
        if (!locked || scene != Scene.NONE && scene != Scene.ALONE) return
        val next = if (!d.you.stopped && d.quote.price > 0) ticketNow() else null
        val isFirst = next != null && d.you.side == 0 && d.you.order == null
        place = Place()
        seat = YOU
        said = ""
        if (battled) {
            if (!isFirst) choose(look.copy(compete = true))
            if (next != null) grow(next, isFirst)
            return
        }
        first = isFirst
        ticket = next
        if (Motion.calm || !chart.ready) return enter()
        scene(Scene.RUSH, 800)
        cue(TOUCH_MS) {
            clashed = Motion.now()
            scene(Scene.CLASH, 1300)
            cue(STAY_MS) { enter() }
        }
    }

    private fun enter() {
        clashed = 0
        battled = true
        if (!first) choose(look.copy(compete = true))
        morphs = false
        if (ticket != null) scene(Scene.ORDER, 1100) else home(1100, 420)
    }

    // --- The order ----------------------------------------------------------------------------------------------------------

    private fun half(v: Double) = round(v * 2) / 2
    fun priceFor(side: Int): Double = arena!!.quote.let { q -> (if (side > 0) q.ask else if (side < 0) q.bid else 0.0).takeIf { it > 0 } ?: q.price }

    /** On a phone nothing hovers over a button, so a new order looks at a long until Short is pressed. */
    private fun ticketNow(side: Int = 1): Ticket {
        val you = arena!!.you
        val order = you.order
        if (you.side != 0) return Ticket(side = you.side, held = you.side, stop = you.stop ?: 0.0, target = you.target ?: 0.0)
        if (order == null) return Ticket(side = side)
        fun away(level: Double?) = if (level == null) 0.0 else abs(level / order.price - 1) * 100
        return Ticket(side = order.side, limit = order.price, share = 0, qty = order.qty, leverage = order.leverage.toInt(), stop = away(order.stop), target = away(order.target))
    }

    /** The card grows into the order while the other parts leave: the way of Return, backwards. */
    private fun grow(next: Ticket, isFirst: Boolean) {
        ticket = next
        first = isFirst
        place = Place()
        seat = YOU
        said = ""
        morphs = scene == Scene.NONE
        scene(Scene.ORDER, 1000, swing)
    }

    fun newOrder(side: Int = 1) {
        val d = arena ?: return
        if (d.quote.price <= 0 || d.you.stopped || joining || ordering) return
        if (locked) join() else grow(ticketNow(side), false)
    }

    /** How far the user is from the next one in the ranking, null while they are not in it. */
    fun gap(field: List<SeatView>): String? {
        val mine = field.indexOfFirst { it.id == YOU }
        val next = field.getOrNull(if (mine > 0) mine - 1 else 1)
        if (mine < 0 || next == null) return null
        val apart = abs(next.equity - field[mine].equity)
        return if (apart < 0.005) tr("Level with {0}", nameOf(next.id)) else tr(if (mine > 0) "{0} behind {1}" else "{0} ahead of {1}", "$" + number(apart), nameOf(next.id))
    }

    fun change(next: Ticket) { ticket = next; said = "" }

    fun reckon(side: Int? = null): Reckoning? {
        val t = ticket ?: return null
        val d = arena ?: return null
        val you = d.you
        if (t.held != 0) {
            val price = d.quote.price
            val wrong = if (t.stop > 0 && (t.stop - price) * t.held >= 0) "The stop has to be ${if (t.held > 0) "below" else "above"} the price now"
            else if (t.target > 0 && (t.target - price) * t.held <= 0) "The target has to be ${if (t.held > 0) "above" else "below"} the price now" else ""
            return Reckoning(t, t.held, you.entry, you.qty, you.qty * you.entry, t.stop, t.target, wrong)
        }
        val look = side ?: t.side
        val way = if (look == 0) 1 else look
        val entry = if (t.limit > 0) t.limit else priceFor(look)
        val qty = if (t.share > 0) floor(you.equity * t.share / entry) / 100 else t.qty
        val value = qty * entry
        fun level(part: Double, sign: Int) = if (part <= 0) 0.0 else half(entry * (1 + sign * way * part / 100))
        val wrong = if (qty < 0.0001) "Enter a size above zero" else if (value > you.equity * CAP / 100 * 1.005) "One position can hold $CAP% of your equity at most" else ""
        return Reckoning(t, way, entry, qty, value, level(t.stop, -1), level(t.target, 1), wrong)
    }

    /** Carries out one action. then runs with the state after it. */
    private fun trade(name: String, action: HandAction, then: () -> Unit = {}) {
        if (busy.isNotEmpty()) return
        busy = name
        beside({ engine.tradeByHand(action) }) { refused ->
            busy = ""
            if (refused == null) then() else if (scene == Scene.ORDER) said = refused else say(YOU, tr("Nothing was changed"), heard(refused))
        }
    }

    fun cancelOrder() = trade("cancel", HandAction.Cancel) { say(YOU, tr("You cancelled the limit order"), tr("Nothing was traded")) }
    fun closePosition(part: Int) = trade("close", HandAction.Close(part))
    fun saveLevels() {
        val t = ticket ?: return
        trade("levels", HandAction.Levels(t.stop.takeIf { it > 0 }, t.target.takeIf { it > 0 })) {
            say(YOU, tr("Stop and target saved"), tr("{0}, {1}", if (t.stop > 0) tr("Stop {0}", number(t.stop)) else tr("No stop"), if (t.target > 0) tr("target {0}", number(t.target)) else tr("no target")))
            back()
        }
    }

    /** Off it goes. A limit order waits on the chart until its price comes; one whose price is there already goes at once. at: where the button is. */
    fun send(side: Int, at: Pair<Float, Float>) {
        var t = ticket ?: return
        val d = arena ?: return
        if (t.limit > 0 && (t.limit - d.quote.price) * side >= 0) { t = t.copy(limit = 0.0); ticket = t }
        val r = reckon(side) ?: return
        val isFirst = first
        trade("place", HandAction.Open(HandOrder(side, r.qty, t.leverage, t.limit.takeIf { it > 0 }, r.stop.takeIf { it > 0 }, r.target.takeIf { it > 0 }))) {
            // The state comes a moment later than the answer; the order knows itself whether it waits.
            val waits = t.limit > 0
            if (isFirst) choose(look.copy(compete = true))
            if (waits) say(YOU, tr("Your limit order is waiting"), if (side > 0) tr("Long {0} at {1}", eth(r.qty), number(t.limit)) else tr("Short {0} at {1}", eth(r.qty), number(t.limit)))
            morphs = false
            scene(Scene.SENT)
            flights.send(side, r.value, at, if (waits) t.limit else null) {
                if (scene != Scene.SENT) return@send
                won = isFirst
                cue(if (isFirst) 2600 else 1300) { home(1700, 1150, swing) }
            }
        }
    }

    // --- What the chart shows ---------------------------------------------------------------------------------------------------

    /** The open trades, each with a bead on the chart. */
    fun marks(d: ArenaState): List<Mark> = d.seats().mapNotNull { s -> s.openedAt?.takeIf { s.side != 0 }?.let { Mark(s.id, it, s.entry) } }

    private fun seatLevels(d: ArenaState): Levels? {
        val s = d.seat(seat)
        if (flights.arriving(seat)) return null
        s.order?.let { return Levels(s.id, SEATS.getValue(YOU).hex, it.price, it.stop, it.target, it.placedAt, waiting = true) }
        return if (s.side == 0) null else Levels(s.id, SEATS.getValue(s.id).hex, s.entry, s.stop, s.target, s.openedAt ?: d.candles.getValue(1).last().t)
    }

    private var sight = emptyList<Double>() // the prices of the order that have to be in view

    fun chartInput(): ChartInput? {
        val d = arena ?: return null
        var edit: Edit? = null
        if (scene == Scene.ORDER) reckon()?.let { r ->
            // As far up as down, so that looking at the other way moves nothing.
            val far = maxOf(0.3, r.t.stop, r.t.target).coerceAtMost(1.3) / 100
            val middle = if (r.t.limit > 0) r.t.limit else d.quote.price
            val way = r.t.held != 0 || r.t.side != 0
            sight = if (r.t.held != 0) listOf(r.entry, r.stop, r.target) else listOf(middle * (1 - far), middle * (1 + far))
            edit = Edit(r.entry, r.stop.takeIf { way && it > 0 }, r.target.takeIf { way && it > 0 })
        }
        val onStage = joining || ordering
        val single = scene == Scene.ALONE
        return ChartInput(
            candles = d.candles[look.candleMinutes].orEmpty(), minutes = look.candleMinutes, price = d.quote.price, day = d.candles[15].orEmpty().takeLast(96).map { it.c },
            dark = night, averages = look.averages, offline = offline, quiet = news || single || over != Over.NONE, alone = single, out = joining, sun = if (scene == Scene.CLASH) 1f else 0f,
            marks = marks(d), seat = seatLevels(d), edit = edit,
            levels = if (!onStage) (if (look.fitOrders) d.seats().filter { it.side != 0 }.flatMap { listOfNotNull(it.stop, it.target) } else emptyList()) else if (look.fitTicket) sight else emptyList(),
        )
    }

    companion object {
        private const val TOUCH_MS = 1400 // the panes start after 300 ms and touch at 36.7% of three seconds
        private const val STAY_MS = 2600
        private const val ASK_MS = 500L
        private const val RECENT = 6 // commands that Find remembers
        private const val AHEAD = 5 // so many of the newest articles are loaded ahead of time
        private const val AHEAD_MS = 6000L // one after another, with a pause
    }
}
