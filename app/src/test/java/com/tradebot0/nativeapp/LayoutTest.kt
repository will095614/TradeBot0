package com.tradebot0.nativeapp

import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.tradebot0.nativeapp.ui.Fit
import com.tradebot0.nativeapp.ui.Places
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The arena in every window a phone, a folding phone, a tablet or a divided screen can have. */
class LayoutTest {
    private class Box(val name: String, val left: Dp, val top: Dp, val right: Dp, val bottom: Dp) {
        fun over(o: Box) = left < o.right && o.left < right && top < o.bottom && o.top < bottom
        override fun toString() = "$name [$left $top $right $bottom]"
    }

    private fun box(name: String, x: Dp, y: Dp, w: Dp, h: Dp) = Box(name, x, y, x + w, y + h)

    /** So high are the price at the top and the order, as measured on screens; the order ends where it may. */
    private fun headHigh(fit: Fit, order: Boolean) = if (fit.low || fit.squat) 60.dp else if (order && !fit.wide) 78.dp else if (fit.tight) 94.dp else 102.dp

    /** Goes through all windows and names those where something is wrong. */
    private fun everywhere(check: (Places, Boolean, String) -> Unit) {
        val wrong = ArrayList<String>()
        for (w in 320..1400 step 12) for (h in 320..1400 step 12) for (turned in listOf(false, true)) for (order in listOf(false, true)) {
            val fit = Fit(w.dp, h.dp)
            if (h < 340 && !fit.wide) continue // smaller than Android lets a window become
            val start = if (turned && fit.wide) 40.dp else 0.dp // the camera at the side
            val top = if (fit.low) 0.dp else 40.dp
            val high = if (fit.low) 330.dp else 400.dp
            val most = Places(fit, top, 24.dp, start, 0.dp, headHigh(fit, order), high).orderMost
            try { check(Places(fit, top, 24.dp, start, 0.dp, headHigh(fit, order), minOf(high, most)), order, "$w x $h" + if (order) ", order" else "") } catch (e: AssertionError) { wrong += e.message!! }
        }
        assertEquals("in ${wrong.size} windows", emptyList<String>(), wrong.filterIndexed { i, _ -> i % (wrong.size / 30 + 1) == 0 })
    }

    private fun parts(p: Places, order: Boolean): List<Box> = buildList {
        val fit = p.fit
        val left = p.partsLeft(order)
        if (order) {
            add(box("order", p.orderLeft, p.orderTop, p.orderWide, p.foot - p.orderTop - (if (fit.wide) p.orderTop - p.headTop else 0.dp)))
            if (p.orderControls) add(box("controls", left, p.orderControlsTop, if (fit.wide) p.orderLeft - p.gap - left else p.right - left, p.controlsHigh))
        } else {
            add(if (fit.low) box("rail", p.left, p.headTop, p.railWide, p.foot - p.headTop) else if (fit.wide) box("rail", p.left, p.headTop, p.railWide, 252.dp) else box("navigation", p.left, p.navTop, p.right - p.left, p.navHigh))
            if (p.controls) add(box("controls", left, p.controlsTop, p.chartRight - left, p.controlsHigh))
            add(box("you", if (fit.wide) p.columnLeft else p.left, p.youTop, if (fit.wide) p.columnWide else p.right - p.left, p.youHigh))
            if (p.stripHigh > 0.dp) add(box("bots", p.chartLeft, p.stripTop, p.right - p.chartLeft, p.stripHigh))
        }
        if (!p.hidden(order)) add(box("price", left, p.headTop, 150.dp, p.headBottom - p.headTop))
    }

    @Test
    fun `nothing covers anything else or leaves the window`() = everywhere { p, order, where ->
        val parts = parts(p, order)
        for (a in parts) {
            assertTrue("$where: $a", a.left >= p.start && a.top >= p.top && a.right <= p.w && a.bottom <= p.h && a.right > a.left && a.bottom > a.top)
            for (b in parts) if (a !== b) assertTrue("$where: $a covers $b", !a.over(b))
        }
    }

    @Test
    fun `the chart keeps enough room`() = everywhere { p, order, where ->
        if (p.hidden(order)) return@everywhere
        val room = p.room(order, alone = false, all = !order)
        assertTrue("$where: ${room.right - room.left} wide", room.right - room.left >= if (order) 100 else 150)
        assertTrue("$where: ${room.bottom - room.top} high", room.bottom - room.top >= 33)
        val below = if (order) (if (p.orderControls) p.orderControlsTop else if (p.fit.wide) p.foot else p.orderTop) else p.controlsTop
        assertTrue("$where: the candles end at ${room.bottom}, the bar begins at $below", room.bottom <= below.value)
    }

    @Test
    fun `the seats and the order are wide enough for their words`() = everywhere { p, order, where ->
        if (order) assertTrue("$where: order ${p.orderWide}", p.orderWide >= 300.dp && p.orderMost >= 240.dp)
        else assertTrue("$where: you", (if (p.fit.wide) p.columnWide else p.right - p.left) >= 230.dp)
    }
}
