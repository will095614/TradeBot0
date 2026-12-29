package com.tradebot0.nativeapp.ui

/*
 * Where the user is, and where from. Whatever is closed, by its button, by a touch beside it or with the back button of the
 * phone, leads back to what it was opened from. Only the navigation starts afresh.
 */

/** What lies over the arena or the news, the lowest first. */
data class Pile(val all: List<Over> = emptyList()) {
    constructor(vararg all: Over) : this(all.toList())

    /** What can be seen and touched. NONE: nothing lies over the arena or the news. */
    val top: Over get() = all.lastOrNull() ?: Over.NONE

    /** The page that is open, also while a card lies on it: what the navigation marks. NONE: the arena or the news itself. */
    val page: Over get() = all.lastOrNull { it == Over.PANEL || it.isPage } ?: Over.NONE

    operator fun contains(what: Over) = what in all
}

/**
 * news: the news instead of the arena. story: the one that is read. storyFrom: where it was opened, if not in the list of the
 * news. newsFrom: where the news were opened, if not from the navigation.
 */
data class Place(val news: Boolean = false, val story: String? = null, val pile: Pile = Pile(), val storyFrom: Place? = null, val newsFrom: Place? = null) {
    /** Something opens over what is on top. If it is already there, what lies above it closes. */
    fun with(what: Over) = copy(pile = Pile(pile.all.takeWhile { it != what } + what))

    fun without(what: Over) = copy(pile = Pile(pile.all - what))

    /** Everything closes that lies over the arena, the news, or the panel of either. */
    fun cleared() = copy(pile = Pile(pile.all.filter { it == Over.PANEL }))

    /** The arena or the news, chosen in the navigation. A story that is open stays open. */
    fun visited(toNews: Boolean) = Place(toNews, story.takeIf { toNews })

    /** Another page, chosen in the navigation: it takes the place of the others. Find and the settings lead back to the panel they were opened from. */
    fun turned(to: Over): Place = when {
        to != Over.PANEL -> copy(pile = Pile(pile.all.filter { it == Over.PANEL } + to))
        story != null && storyFrom != null && storyFrom.news && Over.PANEL in storyFrom.pile -> storyFrom.turned(to) // the story was opened there
        else -> copy(pile = Pile(to))
    }

    /** The list of the news, from a link. */
    fun allNews() = Place(news = true, newsFrom = this)

    /** A story opens. beside: the list stands next to it, so that another one can be chosen without going back. */
    fun reading(id: String, beside: Boolean = false) =
        if (news && pile.top == Over.NONE) copy(story = id, storyFrom = storyFrom.takeIf { beside }) else Place(news = true, story = id, storyFrom = this)

    fun read(): Place = storyFrom ?: copy(story = null)

    /** Where the back button leads. null: nowhere, this is the arena. */
    fun back(beside: Boolean = false): Place? = when {
        pile.top != Over.NONE -> without(pile.top)
        news && story != null && (!beside || storyFrom != null) -> read()
        news -> newsFrom ?: Place()
        else -> null
    }
}
