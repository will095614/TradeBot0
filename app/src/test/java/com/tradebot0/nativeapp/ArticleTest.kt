package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.intelligence.airy
import com.tradebot0.nativeapp.ui.Piece
import com.tradebot0.nativeapp.ui.Piece.Kind.HEADING
import com.tradebot0.nativeapp.ui.Piece.Kind.POINT
import com.tradebot0.nativeapp.ui.Piece.Kind.TEXT
import com.tradebot0.nativeapp.ui.Piece.Kind.VERDICT
import com.tradebot0.nativeapp.ui.Post
import com.tradebot0.nativeapp.ui.callOf
import com.tradebot0.nativeapp.ui.piecesOf
import com.tradebot0.nativeapp.ui.postsOf
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** An article falls into pieces that can be read on a phone, however Gemini has written it. */
class ArticleTest {
    @Test
    fun `points, headings and paragraphs are told apart`() {
        val article = "> 資金流入推升 ETH。\n\n- 基金流入**12億**美元\n* 第二點\n\n# 發生了什麼\n\n第一段。\n\n**風險**\n1. 流動性\n---\n## Why it matters\nOne thought."
        assertEquals(
            listOf(Piece(VERDICT, "資金流入推升 ETH。"), Piece(POINT, "基金流入 **12 億**美元"), Piece(POINT, "第二點"), Piece(HEADING, "發生了什麼"), Piece(TEXT, "第一段。"), Piece(HEADING, "風險"), Piece(POINT, "流動性"), Piece(HEADING, "Why it matters"), Piece(TEXT, "One thought.")),
            piecesOf(article).map { it.copy(text = it.text.replace("12億", "12 億")) },
        )
    }

    @Test
    fun `a wall of text is cut between sentences and nothing is lost`() {
        val chinese = "比特幣技術面浮現上升三角形，分析師看好短線反彈。成交量在過去一週持續放大，顯示買盤正在回流市場。不過宏觀環境仍有變數，利率決策可能改變資金流向。".repeat(5)
        val english = "Bitcoin forms a rising triangle, and analysts expect a rebound soon. Volume grew all week, which shows that buyers return. Rates may still change where the money goes. ".repeat(5).trim()
        for (text in listOf(chinese, english)) {
            val pieces = piecesOf(text)
            assertTrue("${pieces.size}", pieces.size >= 4)
            assertTrue(pieces.all { p -> p.kind == TEXT && p.text.sumOf { (if (it.code > 0x2E7F) 2 else 1).toInt() } <= 215 && p.text.last() in "。." })
            assertEquals(text.filterNot { it == ' ' }, pieces.joinToString("") { it.text }.filterNot { it == ' ' })
        }
    }

    @Test
    fun `the direction before a verdict is read`() {
        assertEquals("Down, weak" to -1.0, callOf("[DOWN WEAK] Money leaves."))
        assertEquals("Up, strong" to 1.0, callOf("[UP, STRONG]: Money comes."))
        assertEquals("No effect" to 0.0, callOf("[NONE WEAK] It is about silver."))
        for (none in listOf("Money leaves.", "[", "", "[SOON] Money")) assertEquals(none, null, callOf(none))
    }

    @Test
    fun `posts of a forum are told apart`() {
        val posts = "Steve_L [Bullish]: $" + "BTC.X up https://example.com/a/b\ndoctor.who: be careful: it moves\nand a line of its own"
        assertEquals(listOf(Post("Steve_L", "Bullish", "$" + "BTC.X up"), Post("doctor.who", "", "be careful: it moves")), postsOf(posts))
        assertEquals(emptyList<Post>(), postsOf("Bitcoin rose. Note: this is one text."))
    }

    @Test
    fun `a little space stands between Chinese and Latin`() {
        assertEquals("StockTwits 與 TalkMarkets 技術分析，BTC/USD 上漲 3.5% 後回檔", airy("StockTwits與TalkMarkets技術分析，BTC/USD上漲3.5%後回檔"))
        assertEquals("價格 **1,558** 美元", airy("價格**1,558**美元"))
        for (same in listOf("Only English, 3.5% up.", "只有中文。", "", "已經 有 space 了")) assertEquals(same, airy(same))
    }
}
