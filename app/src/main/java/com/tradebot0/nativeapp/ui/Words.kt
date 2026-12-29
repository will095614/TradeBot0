package com.tradebot0.nativeapp.ui

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import com.tradebot0.nativeapp.intelligence.LANGUAGES

/**
 * The words of the app in three languages, from assets/words.txt. English is written where it is shown, and is the key at
 * the same time: tr() finds the same words in the language in use. One line for each: English | Traditional Chinese, as in
 * Taiwan | Simplified Chinese, as in mainland China. {0}, {1} ... stand for what is put in. What follows a # only tells two
 * meanings of one English word apart.
 *
 * The part after "=== heard ===" is what the engine says. It speaks English only, so its words are found again by heard(),
 * also with a number or a name in them. What is not there, such as a file name, stays as it is.
 */
object Words {
    /** Of the language in use; 0 is English. Whatever shows a text is drawn anew when it changes. */
    private var column by mutableIntStateOf(0)
    private var book = emptyMap<String, List<String>>()
    private var engineBook = emptyMap<String, List<String>>()
    private var patterns = emptyList<Pair<Regex, List<String>>>() // the lines with something in them, as patterns that find it
    private val echoes = HashMap<String, String>()

    val language: String get() = LANGUAGES[column].first
    val inEnglish: Boolean get() = column == 0

    fun load(text: String) {
        val (own, engine) = text.split("=== heard ===").map { part -> part.lines().filter { it.isNotBlank() }.map { it.split(" | ") }.associateBy { it[0] } }
        book = own
        engineBook = engine
        patterns = engine.values.filter { "{" in it[0] }.map { row -> Regex(row[0].split(Regex("\\{\\d\\}")).joinToString("(.+?)") { Regex.escape(it) }) to row }
        echoes.clear()
    }

    /** Goes on in another language. */
    fun speak(language: String) {
        column = LANGUAGES.indexOfFirst { it.first == language }.coerceAtLeast(0)
        echoes.clear()
    }

    private val HOLE = Regex("\\{(\\d)\\}")

    fun find(text: String): String = if (column == 0) text.substringBefore('#') else book[text]?.get(column) ?: text.substringBefore('#')
    fun fill(text: String, values: List<String>): String = if (values.isEmpty()) text else pieces(text).joinToString("") { it.toString().takeIf { _ -> it is String } ?: values.getOrElse(it as Int) { "" } }

    /** The text cut at its holes: words, and the numbers of what comes between them. */
    fun pieces(text: String): List<Any> {
        val out = ArrayList<Any>()
        var from = 0
        for (hole in HOLE.findAll(text)) {
            if (hole.range.first > from) out += text.substring(from, hole.range.first)
            out += hole.groupValues[1].toInt()
            from = hole.range.last + 1
        }
        if (from < text.length) out += text.substring(from)
        return out
    }

    fun hear(text: String): String {
        if (column == 0 || text.isEmpty()) return text
        return echoes.getOrPut(text) {
            if (echoes.size > 400) echoes.clear()
            (engineBook[text] ?: book[text])?.let { return@getOrPut it[column] }
            val (found, row) = patterns.firstNotNullOfOrNull { (pattern, row) -> pattern.matchEntire(text)?.let { it to row } } ?: return@getOrPut text
            fill(row[column], found.groupValues.drop(1).map { part -> part.split(", ").joinToString("、") { hear(it) } })
        }
    }
}

/** These words, which are written in English, in the language in use. */
fun tr(text: String, vararg values: Any): String = Words.fill(Words.find(text), values.map { it.toString() })

/** The same for what the engine says, where only the finished sentence is known. */
fun heard(text: String): String = Words.hear(text)
