package com.tradebot0.nativeapp.intelligence

import com.tradebot0.nativeapp.arena.OrderSide
import com.tradebot0.nativeapp.arena.rounded
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.now
import java.time.LocalDate
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

enum class Bias(val way: Int) { BIDIRECTIONAL(0), LONG_ONLY(1), SHORT_ONLY(-1), HOLD_CASH(0) }

/** What the screen shows of a story. */
data class StoryView(val id: String, val ts: Double, val source: String, val domain: String, val headline: String, val summary: String, val urgency: Int, val sentiment: Double, val actions: List<BotAction>, val link: String = "")

data class Direction(val bias: Bias = Bias.BIDIRECTIONAL, val risk: Double = 1.0, val confidence: Double = 0.5, val blockedToday: Int = 0, val weight: Weight = Weight(0.0, 0.0, 0.0))

data class AiStatus(
    val online: Boolean = false, val trouble: String = "", val retrySec: Int = 0, val model: String = DEFAULT_MODEL, val modelInUse: String = DEFAULT_MODEL,
    val requests: Int = 0, val failed: Int = 0, val tokens: Long = 0, val reading: Boolean = false,
)

/** text: the article, or null and the reason why there is none, and how many seconds until it is worth asking again. */
class ArticleAnswer(val text: String?, val reason: String = "", val retrySec: Int = 0)

/** How much a story weighs: by its source, its urgency and its age. */
private val TIER_WEIGHTS = mapOf(0 to 1.5, 1 to 1.2, 2 to 1.0, 3 to 0.7)
private const val WINDOW_MIN = 60.0
private const val HALF_LIFE_MIN = 60.0
private const val FRESHEST = 30

/** True when two titles share most of their words. */
private fun sameStory(a: Story, b: Story): Boolean {
    val (one, two) = listOf(a, b).map { s -> s.key.split(' ').filter { it.length > 2 }.toSet() }
    return one.isNotEmpty() && two.isNotEmpty() && one.intersect(two).size.toDouble() / one.union(two).size >= 0.6
}

/** The lean of the past hour's news from -1 to 1, their urgency from 1 to 10, and how many fresh stories that is. */
data class Weight(
    val lean: Double, val urgency: Double, val coverage: Double,
    val shares: List<Pair<String, Double>> = emptyList(), // the stories behind it by their id, the heaviest first, each with its share of the whole
)

/** One story carried by several outlets has one vote, that of its heaviest version. */
fun weigh(stories: List<Story>, now: Double): Weight {
    class Vote(val weight: Double, val fresh: Double, val story: Story)
    val kept = ArrayList<Vote>()
    stories.mapNotNull { s ->
        val age = max(0.0, now - s.ts) / 60.0
        val fresh = 0.5.pow(age / HALF_LIFE_MIN)
        if (age <= WINDOW_MIN) Vote((TIER_WEIGHTS[s.tier] ?: 1.0) * (0.5 + s.urgency / 10.0) * fresh, fresh, s) else null
    }.sortedByDescending { it.weight }.forEach { v -> if (kept.none { sameStory(v.story, it.story) }) kept.add(v) }
    val votes = kept.sortedByDescending { it.fresh }.take(FRESHEST)
    val total = votes.sumOf { it.weight }
    if (total <= 0.0) return Weight(0.0, 0.0, 0.0)
    return Weight(votes.sumOf { it.weight * it.story.sentiment } / total, votes.sumOf { it.weight * it.story.urgency } / total, votes.sumOf { it.fresh }, votes.sortedByDescending { it.weight }.map { it.story.id to it.weight / total })
}

/**
 * What the news mean for trading: which way the bots may go, and how large.
 *
 * Only Gemini gives a direction, and only as far as the scored news carry it: its answer is untrusted text, so the rules
 * it is asked to follow are checked here. Without a key the news are shown, and the bots trade on prices alone.
 */
class MacroCommander(private val client: GeminiClient, private val collector: NewsCollector) {
    private val lock = ReentrantLock()
    private val retelling = Any()
    /** How prices stand, and what they did since this moment. In words, for Gemini. */
    @Volatile var market: (Double) -> String = { "" }
    @Volatile var language = "en"
        private set
    private var stories = emptyList<Story>() // the newest first
    @Volatile var shown = emptyList<StoryView>()
        private set
    private var judged = emptyList<String>() // the stories the present direction was made of

    private var bias = Bias.BIDIRECTIONAL
    private var risk = 1.0
    private var confidence = 0.5
    private var lean = 0.0
    private var since = 0.0 // when the direction was last confirmed
    private var call = 0 to 0.0 // which way it points, and the price then
    private var rejected = 0 to 0.0 // the last one the market did not follow, and when
    private var blocked = LocalDate.now() to 0
    private var weighed: Triple<List<Story>, Long, Weight>? = null // the news as they weigh this minute

    // --- Looking at the news -----------------------------------------------------------------------

    /** Fetches what is new, has it read, and judges the direction. Takes a while, so it runs beside the market. */
    fun refresh(stopped: () -> Boolean) {
        val online = client.goOnline()
        val found = collector.fetch(stopped)
        if (stopped()) return
        val offered = if (online) NewsCollector.pick(found, READ_BY_GEMINI) else emptyList()
        // Reading takes Gemini a while. Until then the stories are there in the words of their source.
        if (offered.isNotEmpty()) lock.withLock {
            val known = stories.map { it.key }.toSet()
            stories = (offered.filter { it.key !in known } + stories).sortedByDescending { it.ts }.take(KEPT_STORIES)
            show()
        }
        var read = if (offered.isNotEmpty()) readWithGemini(client, offered, language) else emptyList()
        if (read.isEmpty()) read = NewsCollector.pick(found.filter { isEnglish(it.title) }, READ_BY_RULES).filter(::readByRules)
        collector.done(read)
        val evidence = lock.withLock {
            val kept = stories.filter { it !in offered || it in read } // what nobody could read goes again
            val known = kept.map { it.key }.toSet()
            stories = (read.filter { it.key !in known } + kept).sortedByDescending { it.ts }.take(KEPT_STORIES)
            show()
            stories
        }
        if (online && !stopped()) {
            judge(evidence, now())
            retell(stopped)
        }
    }

    // --- In another language ------------------------------------------------------------------------

    /** The stories on the screen that Gemini can still be asked for in the language in use. The caller holds the lock. */
    private fun untold(): List<Story> =
        if (!client.online || client.waitLeft() > 0.0) emptyList() else stories.take(SHOWN_STORIES).filter { !it.told.containsKey(language) && language !in it.asked }

    /** Goes on in another language. True when there are stories to retell(). */
    fun speak(next: String): Boolean = lock.withLock {
        language = next
        show()
        untold().isNotEmpty()
    }

    /** Has Gemini read the stories on the screen again, in the language in use. What they mean for trading stays. */
    fun retell(stopped: () -> Boolean) = synchronized(retelling) {
        val (wanted, untold) = lock.withLock { language to untold() }
        for (part in listOf(untold.take(RETOLD_FIRST), untold.drop(RETOLD_FIRST))) {
            if (part.isEmpty() || stopped() || wanted != language) return
            val read = readWithGemini(client, part, wanted)
            lock.withLock {
                if (client.online && client.trouble.isEmpty()) part.forEach { it.asked.add(wanted) } // it was asked, so once is enough
                if (read.isNotEmpty()) show()
            }
        }
    }

    /** How many seconds to wait until the next look at the news. */
    fun refreshEvery(usual: Double) = if (client.waitLeft() > 0.0) max(usual, SLOW_NEWS_SEC) else usual

    /** Asks Gemini for the direction, once for each new state of the news. */
    private fun judge(evidence: List<Story>, now: Double) {
        val w = weigh(evidence, now)
        val newest = evidence.take(15).map { it.id }
        if (newest.isEmpty() || newest == judged) return
        fun f(pattern: String, v: Double) = pattern.format(Locale.US, v)
        val items = evidence.take(15).joinToString("\n") { "- [${it.source} | Urg ${it.urgency}/10 | Sent ${f("%+.2f", it.sentiment)}] ${it.words(language).second}" }
        val answer = client.ask(
            JUDGE,
            "Analyze this live intelligence digest and declare the direction:\n\n$items\n\n" +
                "Weighted reference (deterministic, tier/urgency/60-min half-life): S=${f("%+.2f", w.lean)}, U=${f("%.1f", w.urgency)}, N=${f("%.1f", w.coverage)}. " +
                "A directional call needs N>=2, S pointing the same way (at least 0.15) and confidence>=0.6; " +
                "HOLD_CASH needs S<-0.65, U>=9 and confidence>=0.8. Calls that miss these are ignored.",
            maxTokens = 600,
        ) ?: return // the present direction stays until its time is up
        accept(answer, w, newest, now)
    }

    /** Takes over what Gemini claims, as far as the scored news carry it. */
    internal fun accept(answer: Map<*, *>, w: Weight, newest: List<String>, now: Double) = lock.withLock {
        val claimed = Bias.entries.firstOrNull { it.name == answer.at("directional_bias").toString().uppercase() }
        val certain = clamped(answer.at("confidence"), 0.5, 0.0, 1.0)
        val size = clamped(answer.at("risk_multiplier"), 1.0, 0.5, 1.5)
        judged = newest
        lean = w.lean
        bias = supported(claimed, certain, w, now)
        risk = if (bias != claimed) min(1.0, size) else size // no larger trades because of a claim that does not hold
        confidence = certain
        since = now
    }

    /** The claimed direction, or both ways when the scored news do not carry it. */
    private fun supported(claimed: Bias?, certain: Double, w: Weight, now: Double): Bias {
        val none = Bias.BIDIRECTIONAL
        if (claimed == null || w.coverage < MIN_COVERAGE || certain < MIN_CONFIDENCE) return none
        if (claimed == Bias.HOLD_CASH) return if (w.lean < CASH_LEAN && w.urgency >= CASH_URGENCY && certain >= CASH_CONFIDENCE) claimed else none
        val refuted = claimed.way == rejected.first && now - rejected.second < REJECT_SEC
        return if (claimed.way != 0 && claimed.way * w.lean >= MIN_LEAN && !refuted) claimed else none
    }

    // --- What it means for a trade ---------------------------------------------------------------------

    private fun goNeutral() {
        bias = Bias.BIDIRECTIONAL
        risk = 1.0
        confidence = 0.5
    }

    /** A direction ends when nothing has confirmed it for so long. By then all the news behind it have left the window. */
    private fun expire() {
        if (since > 0.0 && now() - since > DIRECTION_SEC) {
            goNeutral()
            since = 0.0
        }
    }

    /** Whether the news let a bot open a trade this way. Closing never needs to ask. */
    fun allows(side: OrderSide): Boolean = lock.withLock {
        expire()
        if (bias == Bias.BIDIRECTIONAL || bias.way == side.way) return true
        blocked = LocalDate.now() to blockedToday() + 1
        false
    }

    private fun blockedToday() = if (blocked.first == LocalDate.now()) blocked.second else 0

    /** Drops a direction once the market has clearly moved against it. */
    fun checkPrice(price: Double) = lock.withLock {
        val way = bias.way
        if (way != call.first) call = way to price
        else if (way != 0 && way * (price / call.second - 1.0) <= -REJECT_MOVE) {
            rejected = way to now()
            call = 0 to 0.0
            goNeutral()
        }
    }

    /**
     * How much larger or smaller a trade gets, from 0.5 to 1.5. The more confident the judgement and the more a bot listens
     * to news, the more. A trade grows only when it goes the way the news point.
     */
    fun sizing(sensitivity: Double, side: OrderSide): Double = lock.withLock {
        expire()
        val size = 1.0 + (risk - 1.0) * (max(0.5, confidence) - 0.5) / 0.5 * sensitivity
        val points = if (bias.way != 0) bias.way.toDouble() else lean
        if (size > 1.0 && points * side.way < MIN_LEAN) 1.0 else size
    }

    /** Notes under the newest story what a bot did, its latest action only. */
    fun record(seat: String, action: String) = lock.withLock {
        stories.firstOrNull()?.let { story ->
            story.actions = listOf(BotAction(seat, action, LocalTime.now().format(HOUR))) + story.actions.filter { it.seat != seat }
            show()
        }
    }

    // --- Full articles ----------------------------------------------------------------------------------------

    private fun story(id: String): Story? = lock.withLock { stories.firstOrNull { it.id == id } }

    /** The full article about a story in the language in use, written by Gemini the first time it is asked for. */
    fun article(id: String): ArticleAnswer {
        val language = language
        val story = story(id) ?: return ArticleAnswer(null, "this story is gone")
        synchronized(story.writing) { // whoever asks for it meanwhile gets the same one
            story.articles[language]?.let { return ArticleAnswer(it) }
            if (!client.online) return ArticleAnswer(null, "AI offline")
            story.draft = Story.Draft(language, "", 0)
            val text = writeArticle(client, story, language, collector.material(story), market(story.ts)) { draft, percent -> story.draft = Story.Draft(language, draft, percent) }
            if (text.isNotEmpty()) {
                story.articles[language] = text
                return ArticleAnswer(text)
            }
        }
        val wait = ceil(client.waitLeft()).toInt()
        return if (wait > 0) ArticleAnswer(null, "Gemini quota reached. Try again in about ${ceil(wait / 60.0).toInt()} min", wait) else ArticleAnswer(null, "Gemini gave no usable answer")
    }

    /** How far the article is that is being written now, and what of it is there. Nothing of one in another language. */
    fun draft(id: String): Story.Draft = story(id)?.draft?.takeIf { it.language == language } ?: Story.Draft()

    // --- For the screen ---------------------------------------------------------------------------------------------

    private fun show() {
        shown = stories.take(SHOWN_STORIES).map { s -> s.words(language).let { (headline, summary) -> StoryView(s.id, s.ts, s.source, s.domain, airy(headline), airy(summary), s.urgency, s.sentiment, s.actions, s.link) } }
    }

    fun direction(): Direction = lock.withLock {
        expire()
        Direction(bias, rounded(risk, 2), rounded(confidence, 2), blockedToday(), weightNow())
    }

    /** What the news weigh by now. They lose weight slowly, so once a minute is enough. */
    private fun weightNow(): Weight {
        val minute = (now() / 60).toLong()
        weighed?.let { (of, at, weight) -> if (of === stories && at == minute) return weight }
        return weigh(stories, now()).also { weighed = Triple(stories, minute, it) }
    }

    fun aiStatus(reading: Boolean) = AiStatus(client.online, client.trouble, ceil(client.waitLeft()).toInt(), client.model, client.modelInUse, client.requests, client.failed, client.tokens, reading)

    private companion object {
        const val KEPT_STORIES = 60
        const val SHOWN_STORIES = 25
        const val READ_BY_GEMINI = 8 // stories at a time
        const val READ_BY_RULES = 15
        const val RETOLD_FIRST = 8 // of the stories that are read again in another language: those that are seen without scrolling
        const val SLOW_NEWS_SEC = 900.0 // between two looks at the news while Gemini has no requests left
        const val DIRECTION_SEC = 7200.0

        // What a direction needs, whoever claims it.
        const val MIN_COVERAGE = 1.9 // about two separate fresh stories
        const val MIN_LEAN = 0.15 // the scored news have to point the same way
        const val MIN_CONFIDENCE = 0.6
        const val CASH_LEAN = -0.65
        const val CASH_URGENCY = 8.99
        const val CASH_CONFIDENCE = 0.8

        // It is dropped when the price moves this far against it, and the same one is not accepted again until the news behind it have aged out.
        const val REJECT_MOVE = 0.01
        const val REJECT_SEC = 3600.0
        val HOUR: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

        const val JUDGE = "You are the Supreme Macro Commander governing a 5-strategy ETH/USD crypto trading arena.\n" +
            "Your mission: synthesize real-time news and events and decide which way the strategies may trade.\n" +
            "If conditions strongly favor one direction, command LONG_ONLY or SHORT_ONLY, so that all trades against it are vetoed.\n" +
            "If a black swan or a regulatory crackdown occurs, command SHORT_ONLY or HOLD_CASH.\n" +
            "Most news does not move the market for long. When the evidence is thin, mixed or already old, answer BIDIRECTIONAL with risk_multiplier 1.0.\n" +
            "Output a single JSON object with this exact schema:\n" +
            "{\"directional_bias\": \"LONG_ONLY\" | \"SHORT_ONLY\" | \"BIDIRECTIONAL\" | \"HOLD_CASH\", " +
            "\"risk_multiplier\": float between 0.5 and 1.5, \"confidence\": float between 0.5 and 1.0}"
    }
}
