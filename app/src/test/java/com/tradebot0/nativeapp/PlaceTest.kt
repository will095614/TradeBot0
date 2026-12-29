package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.ui.Over
import com.tradebot0.nativeapp.ui.Over.ASK
import com.tradebot0.nativeapp.ui.Over.EVOLUTION
import com.tradebot0.nativeapp.ui.Over.FIND
import com.tradebot0.nativeapp.ui.Over.NONE
import com.tradebot0.nativeapp.ui.Over.OFFLINE
import com.tradebot0.nativeapp.ui.Over.PANEL
import com.tradebot0.nativeapp.ui.Over.SEAT
import com.tradebot0.nativeapp.ui.Over.SETTINGS
import com.tradebot0.nativeapp.ui.Pile
import com.tradebot0.nativeapp.ui.Place
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Whatever is closed leads back to where it was opened. */
class PlaceTest {
    private val arena = Place()
    private val news = Place(news = true)
    private val market = arena.turned(PANEL)
    private val direction = news.turned(PANEL)

    /** Every place that some presses lead to, in the order in which they are found. */
    private fun places(beside: Boolean): Set<Place> {
        val steps = listOf<(Place) -> Place>({ it.visited(false) }, { it.visited(true) }, { it.turned(PANEL) }, { it.turned(FIND) }, { it.turned(SETTINGS) }, { it.allNews() }, { it.reading("a", beside) }, { it.reading("b", beside) }) +
            listOf(SEAT, EVOLUTION, SETTINGS, ASK).map { what -> { p: Place -> p.with(what) } }
        var last = setOf(arena)
        val all = LinkedHashSet(last)
        repeat(4) { last = last.flatMap { p -> steps.map { it(p) } }.toSet() - all; all += last }
        return all
    }

    @Test fun aCardLeadsBackToThePanelItWasOpenedFrom() {
        for (panel in listOf(market, direction)) {
            val card = panel.with(SEAT)
            assertEquals("the navigation still marks the panel", PANEL, card.pile.page)
            assertEquals(panel, card.back())
        }
    }

    @Test fun aStoryLeadsBackToWhereItWasFound() {
        assertEquals("the direction", direction, direction.reading("a").back())
        assertEquals("the market", market, market.reading("a").back())
        assertEquals("the arena of a tablet", arena, arena.reading("a").back())
        assertEquals("the list", news, news.reading("a").back())
        assertEquals("the settings it asked for lead back to it", news.reading("a"), news.reading("a").with(SETTINGS).back())
    }

    @Test fun allNewsLeadBackToTheMarket() {
        assertEquals(market, market.allNews().back())
        assertEquals("also after a story of the list", market, market.allNews().reading("a").back()!!.back())
        assertEquals("but not after a press in the navigation", arena, market.allNews().visited(true).back())
    }

    @Test fun besideTheListAStoryIsOnlyAChoice() {
        assertEquals("back leaves the news at once", arena, news.reading("a", true).reading("b", true).back(true))
        assertEquals("or leads to the direction the first one was opened from", direction, direction.reading("a", true).reading("b", true).back(true))
    }

    @Test fun questionsLeadBackToTheSettingsAndThoseToThePanel() {
        val asked = direction.turned(SETTINGS).with(ASK)
        assertEquals(direction.turned(SETTINGS), asked.back())
        assertEquals(direction, asked.back()!!.back())
    }

    @Test fun pagesOfTheNavigationTakeEachOthersPlace() {
        assertEquals(arena.turned(SETTINGS), arena.turned(FIND).turned(SETTINGS))
        assertEquals(Pile(PANEL, FIND), direction.turned(SETTINGS).turned(FIND).pile)
        assertEquals("pressed again it stays", direction, direction.turned(PANEL))
        assertEquals(direction, direction.turned(FIND).turned(PANEL))
        assertEquals("a story of the direction gives way to it", direction, direction.reading("a").turned(PANEL))
    }

    @Test fun whateverOpensAnywhereLeadsBackThere() {
        for (beside in listOf(false, true)) for (p in places(beside)) {
            for (what in listOf(SEAT, EVOLUTION, SETTINGS, FIND, ASK)) if (what !in p.pile) assertEquals("$what over $p", p, p.with(what).back(beside))
            assertEquals("all news from $p", p, p.allNews().back(beside))
            if (p.pile.top != NONE || !p.news) assertEquals("a story from $p", p, p.reading("c", beside).back(beside))
        }
    }

    @Test fun backAlwaysEndsInTheArena() {
        for (beside in listOf(false, true)) for (start in places(beside)) {
            var p = start
            var steps = 0
            while (true) { p = p.back(beside) ?: break; assertTrue("$start goes round in circles", ++steps < 30) }
            assertEquals(arena, p)
            assertNull(p.back(beside))
        }
    }

    @Test fun nothingLiesInThePileTwice() {
        assertEquals("the key was removed: back in the settings, without the question", arena.with(SETTINGS), arena.with(SETTINGS).with(ASK).with(SETTINGS))
        for (p in places(false)) assertEquals(p.pile.all.distinct(), p.pile.all)
    }

    @Test fun theConnectionComesBackWhileAQuestionIsOpen() {
        val asked = arena.with(OFFLINE).with(ASK)
        assertEquals(OFFLINE, asked.back()!!.pile.top)
        assertEquals(arena.with(ASK), asked.without(OFFLINE))
    }

    @Test fun clearedLeavesOnlyThePanel() {
        assertEquals(direction, direction.with(SETTINGS).with(ASK).cleared())
        assertEquals(arena, arena.with(FIND).with(EVOLUTION).cleared())
        assertEquals(Over.NONE, arena.pile.page)
    }
}
