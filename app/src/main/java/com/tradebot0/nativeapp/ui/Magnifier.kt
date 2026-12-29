package com.tradebot0.nativeapp.ui

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.AwaitPointerEventScope
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.PointerId
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp

/**
 * Tells what an icon without words does, the way an iPhone does it: while a finger rests on it, it stands large in the
 * middle of the screen with its name below. The finger may move on to the next icon. Letting go only closes it, so nobody
 * pauses the prices by asking what the button is for.
 */
@Stable
class Magnifier {
    class Thing { var name by mutableStateOf(""); var icon by mutableStateOf<@Composable () -> Unit>({ }); var place: LayoutCoordinates? = null }

    internal val things = ArrayList<Thing>()
    internal var shown by mutableStateOf<Thing?>(null)

    /** The one on top at this point of the window. */
    internal fun at(point: Offset): Thing? = things.lastOrNull { it.place?.takeIf { p -> p.isAttached }?.boundsInRoot()?.contains(point) == true }
}

val LocalMagnifier = staticCompositionLocalOf { Magnifier() }

/** Has a name to ask for by holding it. icon: the same as on the button. */
@Composable
fun Modifier.named(name: String, icon: @Composable () -> Unit): Modifier {
    val magnifier = LocalMagnifier.current
    val touch = LocalHapticFeedback.current
    val thing = remember { Magnifier.Thing() }
    SideEffect { thing.name = name; thing.icon = icon }
    DisposableEffect(magnifier) {
        magnifier.things += thing
        onDispose { magnifier.things -= thing; if (magnifier.shown === thing) magnifier.shown = null }
    }
    return onGloballyPositioned { thing.place = it }.pointerInput(magnifier) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
            // Let go or moved away before the time is up: an ordinary touch, which the button hears.
            withTimeoutOrNull(viewConfiguration.longPressTimeoutMillis) {
                while (true) { val now = next(down.id); if (now == null || !now.pressed || (now.position - down.position).getDistance() > viewConfiguration.touchSlop) break }
            }?.let { return@awaitEachGesture }
            magnifier.shown = thing
            touch.performHapticFeedback(HapticFeedbackType.LongPress)
            try {
                while (true) {
                    val now = next(down.id) ?: break
                    now.consume() // the button does not hear that the finger left
                    if (!now.pressed) break
                    val under = thing.place?.takeIf { it.isAttached }?.localToRoot(now.position)?.let(magnifier::at) ?: continue
                    if (under !== magnifier.shown) { magnifier.shown = under; touch.performHapticFeedback(HapticFeedbackType.TextHandleMove) }
                }
            } finally { magnifier.shown = null }
        }
    }
}

private suspend fun AwaitPointerEventScope.next(finger: PointerId) = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull { it.id == finger }

/** The icon that is asked for. It grows out of its button into the middle of the screen, and goes back there. */
@Composable
fun BoxScope.Magnified(magnifier: Magnifier) {
    val thing = magnifier.shown
    var last by remember { mutableStateOf<Magnifier.Thing?>(null) }
    var from by remember { mutableStateOf(Offset.Zero) }
    if (thing != null && thing !== last) last = thing
    val part by animateFloatAsState(if (thing != null) 1f else 0f, tween(if (Motion.calm) 0 else if (thing != null) 340 else 200, easing = EASE), label = "magnified")
    val now = last ?: return
    if (thing == null && part == 0f) { SideEffect { last = null }; return }
    val density = LocalDensity.current
    Column(
        Modifier.align(Alignment.Center).onGloballyPositioned { me ->
            now.place?.takeIf { it.isAttached }?.let { from = it.boundsInRoot().center - me.parentLayoutCoordinates!!.boundsInRoot().center }
        }.graphicsLayer {
            alpha = (part * 1.6f).coerceAtMost(1f)
            scaleX = 0.25f + 0.75f * part
            scaleY = scaleX
            translationX = from.x * (1 - part)
            translationY = from.y * (1 - part)
        }.clearAndSetSemantics { }.widthIn(min = 168.dp, max = 236.dp).clip(RoundedCornerShape(36.dp)).background(Color(15, 37, 51, 240)).lit(36.dp).padding(horizontal = 20.dp).padding(top = 26.dp, bottom = 20.dp),
        Arrangement.spacedBy(14.dp), Alignment.CenterHorizontally,
    ) {
        Swap(now) { shown ->
            Column(verticalArrangement = Arrangement.spacedBy(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(88.dp), Alignment.Center) { CompositionLocalProvider(LocalDensity provides Density(density.density * LARGER, density.fontScale)) { shown.icon() } }
                Say(shown.name, Type.h2, align = TextAlign.Center, lines = 2)
            }
        }
    }
}

private const val LARGER = 3.4f
