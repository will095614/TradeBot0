package com.tradebot0.nativeapp.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tradebot0.nativeapp.intelligence.airy

/* An article as it can be read on a phone: the points that matter in a box, then short paragraphs under headings. */

/** One piece of an article. */
data class Piece(val kind: Kind, val text: String) { enum class Kind { VERDICT, HEADING, POINT, TEXT } }

private const val LONG = 170 // a paragraph with more signs than this is cut between two sentences; a Chinese sign counts as two
private fun long(text: String) = text.sumOf { (if (it.code > 0x2E7F) 2 else 1).toInt() }
private val SENTENCES = Regex("(?<=[。！？])|(?<=[.!?])\\s+(?=[\\p{Lu}\"“])")

/** Cuts an article into its pieces. Gemini writes them as it was asked to, mostly: a paragraph that became too long is cut here. */
fun piecesOf(article: String): List<Piece> = airy(article).lines().map { it.trim() }.filter { it.isNotEmpty() && !Regex("[-*_\\s]+").matches(it) }.flatMap { line ->
    val head = Regex("^#{1,6}\\s*(.+)").find(line) ?: Regex("^\\*\\*([^*]+)\\*\\*[:：]?$").find(line)
    val verdict = Regex("^>\\s*(.+)").find(line)
    val point = Regex("^(?:[-*•·]|\\d{1,2}[.)、])\\s+(.+)").find(line)
    when {
        verdict != null -> listOf(Piece(Piece.Kind.VERDICT, verdict.groupValues[1]))
        head != null -> listOf(Piece(Piece.Kind.HEADING, head.groupValues[1].replace("**", "").trim()))
        point != null -> listOf(Piece(Piece.Kind.POINT, point.groupValues[1]))
        long(line) <= LONG * 1.25 -> listOf(Piece(Piece.Kind.TEXT, line))
        else -> {
            val parts = ArrayList<String>()
            for (sentence in line.split(SENTENCES).map { it.trim() }.filter { it.isNotEmpty() }) {
                val last = parts.lastOrNull()
                if (last != null && long(last) + long(sentence) <= LONG) parts[parts.size - 1] = last + (if (last.last().code > 0x2E7F) "" else " ") + sentence else parts += sentence
            }
            parts.map { Piece(Piece.Kind.TEXT, it) }
        }
    }
}

/** What stands between two pairs of asterisks is strong. A pair that is not closed yet, because the rest is still being written, is left out. */
private fun strong(text: String): AnnotatedString = buildAnnotatedString {
    var from = 0
    for (m in Regex("\\*\\*(.+?)\\*\\*").findAll(text)) {
        append(text.substring(from, m.range.first))
        withStyle(SpanStyle(fontWeight = FontWeight(650), color = Color.White)) { append(m.groupValues[1]) }
        from = m.range.last + 1
    }
    append(text.substring(from).replace("**", ""))
}

private val CALL = Regex("^\\[\\s*(UP|DOWN|NONE)?\\s*[,/]?\\s*(STRONG|MEDIUM|WEAK)?\\s*]?\\s*[:：]?\\s*")

/** The direction that stands in brackets before a verdict, in words, and its sign: "Up, weak". null when there is none, or it is not all there yet. */
fun callOf(verdict: String): Pair<String, Double>? {
    val found = CALL.find(verdict)?.groupValues ?: return null
    val way = when (found[1]) { "UP" -> "Up#price" to 1.0; "DOWN" -> "Down#price" to -1.0; "NONE" -> "No effect" to 0.0; else -> return null }
    val force = when (found[2]) { "STRONG" -> "strong"; "MEDIUM" -> "medium"; "WEAK" -> "weak"; else -> "" }
    return (if (force.isEmpty() || way.second == 0.0) tr(way.first) else tr("{0}, {1}", tr(way.first), tr(force))) to way.second
}

@Composable
private fun Point(text: String, style: TextStyle) = Row(horizontalArrangement = Arrangement.spacedBy(11.dp)) {
    Box(Modifier.padding(top = 9.dp).size(6.dp).clip(RoundedCornerShape(3.dp)).background(ACCENT))
    BasicText(strong(text), Modifier.weight(1f), style)
}

@Composable
fun ArticleText(article: String, modifier: Modifier = Modifier) {
    val pieces = remember(article) { piecesOf(article) }
    val verdict = pieces.takeWhile { it.kind == Piece.Kind.VERDICT }
    val first = pieces.drop(verdict.size).takeWhile { it.kind == Piece.Kind.POINT }
    val read = Type.article.copy(fontSize = 16.5.sp, lineHeight = 28.sp, color = SOFT)
    Column(modifier) {
        if (verdict.isNotEmpty()) Column(Modifier.fillMaxWidth().padding(bottom = 14.dp).clip(RoundedCornerShape(20.dp)).background(ACCENT.copy(alpha = 0.13f)).lit(20.dp, 0.6f).padding(16.dp), Arrangement.spacedBy(6.dp)) {
            val call = callOf(verdict.first().text)
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                Say(tr("For the price of ETH"), Type.bold, color = ACCENT, lines = 1)
                if (call != null) Say(call.first, Type.bold, color = tone(call.second), lines = 1)
            }
            for (p in verdict) BasicText(strong(p.text.replace(CALL, "")), style = Type.h2.copy(fontSize = 17.sp, lineHeight = 26.sp, fontWeight = FontWeight(540)))
        }
        if (first.isNotEmpty()) Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(WELL).padding(16.dp), Arrangement.spacedBy(9.dp)) {
            Say(tr("Key points"), Type.bold, color = ACCENT)
            for (p in first) Point(p.text, Type.body.copy(fontSize = 15.5.sp, lineHeight = 24.sp))
        }
        var before = if (verdict.isEmpty() && first.isEmpty()) null else Piece.Kind.POINT
        for (p in pieces.drop(verdict.size + first.size)) {
            when (p.kind) {
                Piece.Kind.HEADING -> Row(Modifier.padding(top = if (before == null) 0.dp else 28.dp), Arrangement.spacedBy(10.dp), Alignment.CenterVertically) {
                    Box(Modifier.size(4.dp, 18.dp).clip(RoundedCornerShape(2.dp)).background(ACCENT))
                    Say(p.text, Type.h1)
                }
                Piece.Kind.POINT -> Box(Modifier.padding(top = 10.dp)) { Point(p.text, read.copy(lineHeight = 26.sp)) }
                Piece.Kind.TEXT, Piece.Kind.VERDICT -> BasicText(strong(p.text), Modifier.padding(top = if (before == null) 0.dp else if (before == Piece.Kind.HEADING) 9.dp else 15.dp), read)
            }
            before = p.kind
        }
    }
}

/** A post in a forum: who wrote it, what they lean to, and the words without links. */
data class Post(val who: String, val lean: String, val text: String)

private val POST = Regex("^([\\w.-]{2,30})(?: \\[(\\w+)])?: (.+)$")

/** The posts a summary is made of, or none when it is ordinary text. */
fun postsOf(summary: String): List<Post> {
    val lines = summary.lines().map { it.replace(Regex("https?://\\S+"), "").trim() }.filter { it.isNotEmpty() }
    val posts = lines.mapNotNull { line -> POST.find(line)?.let { Post(it.groupValues[1], it.groupValues[2], it.groupValues[3].trim()) } }
    return if (posts.size >= 2 && posts.size * 2 > lines.size) posts else emptyList()
}

/** What is known of a story before the article is there. Posts stand one below the other, the first few of them until more are asked for. */
@Composable
fun Summary(summary: String, modifier: Modifier = Modifier) {
    val posts = remember(summary) { postsOf(summary) }
    if (posts.isEmpty()) return Say(summary, Type.article.copy(fontSize = 16.5.sp, lineHeight = 28.sp), modifier)
    var all by remember(summary) { mutableStateOf(false) }
    Column(modifier.grows(), Arrangement.spacedBy(14.dp)) {
        for (p in if (all) posts else posts.take(FEW)) Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Say(p.who, Type.smallBold, color = MUTED, lines = 1)
                if (p.lean == "Bullish" || p.lean == "Bearish") Say(tr(if (p.lean == "Bullish") "Bullish" else "Bearish"), Type.smallBold, color = if (p.lean == "Bullish") UP else DOWN, lines = 1)
            }
            Say(p.text, Type.body.copy(fontSize = 15.5.sp, lineHeight = 23.sp), color = SOFT)
        }
        if (posts.size > FEW) Button(if (all) tr("Show less") else tr("Show {0} more", posts.size - FEW), high = 38.dp, style = Type.bold) { all = !all }
    }
}

private const val FEW = 4
private val SOFT = Color(228, 239, 244, 240)
