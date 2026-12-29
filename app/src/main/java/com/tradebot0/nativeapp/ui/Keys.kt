package com.tradebot0.nativeapp.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.tradebot0.nativeapp.data.ArenaState
import com.tradebot0.nativeapp.intelligence.cleanKey
import com.tradebot0.nativeapp.intelligence.modelName
import kotlin.math.ceil

/* The key for Gemini: on the first start and in the settings. Nothing is asked and nothing goes on by itself; a key is tested when the user says so, and saved once it works. */

const val KEY_PAGE = "https://aistudio.google.com/apikey"

/** A place for a key, and the buttons to paste and to test it. key: what is typed so far. */
@Composable
fun KeyEntry(stage: Stage, key: String, hint: String, otherwise: String, type: (String) -> Unit) {
    val clipboard = LocalClipboardManager.current
    val focus = LocalFocusManager.current
    var open by remember { mutableStateOf(false) }
    val testing = stage.busy == "key"
    fun take(text: String) { stage.keySaid = null; type(text) }
    LaunchedEffect(stage.keySaid?.state) { if (stage.keySaid?.state == KeySaid.State.GOOD) { open = false; type("") } } // it is saved: nothing of it stays on the screen
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Field(key, hint, Modifier.fillMaxWidth(), style = Type.h3, secret = true, open = open, high = 52.dp, end = {
            if (key.isNotEmpty()) Round(if (open) "hidden" else "eye", tr(if (open) "Hide the key" else "Show the key"), size = 38.dp, filled = false) { open = !open }
        }) { if (!testing) take(it) }
        Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
            Button(tr("Paste"), Modifier.weight(1f), enabled = !testing, high = 44.dp) { clipboard.getText()?.text?.let(::cleanKey)?.takeIf { it.isNotEmpty() }?.let(::take) }
            Button(tr(if (testing) "Testing" else "Test"), Modifier.weight(1f), enabled = key.isNotBlank() && stage.busy.isEmpty(), high = 44.dp) { focus.clearFocus(); stage.saveKey(key) }
        }
        KeyStatus(stage, otherwise)
    }
}

/** What came of a test, or else what there is to know. */
@Composable
fun KeyStatus(stage: Stage, otherwise: String, modifier: Modifier = Modifier) {
    val said = stage.keySaid
    val color = when (said?.state) { KeySaid.State.GOOD -> UP; KeySaid.State.BAD -> DOWN; else -> MUTED }
    Swap(said?.state to (said?.text ?: otherwise), modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite }) { (state, text) ->
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (state == KeySaid.State.GOOD) Icon("check", 20.dp, UP, 2.6f) else if (state == KeySaid.State.BAD) Icon("close", 20.dp, DOWN, 2.4f)
            Say(text, color = color, modifier = Modifier.weight(1f), room = 2)
        }
    }
}

/** Why Gemini reads nothing although there is a key. "" when all is well. */
fun troubleWith(d: ArenaState): String {
    val wait = ceil(d.ai.retrySec / 60.0).toInt()
    return if (wait > 0) tr("Quota reached. Next try in about {0} min", wait) else if (d.ai.trouble == "quota") tr("The quota of your key is used up") else if (d.ai.trouble == "connection") tr("Google cannot be reached") else ""
}

/** The key in the settings: the one that is saved, how it does and what can be done with it, or a place for a new one. */
@Composable
fun KeySettings(stage: Stage, d: ArenaState) {
    val browse = rememberBrowser()
    var key by remember { mutableStateOf("") }
    var changing by remember { mutableStateOf(false) }
    LaunchedEffect(stage.keySaid?.state) { if (stage.keySaid?.state == KeySaid.State.GOOD) changing = false }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Column { Say(tr("Gemini API key"), Type.h3); Say(tr("Optional. Lets TradeBot0 read the news. Android encrypts it on this phone"), color = MUTED) }
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp)).background(WELL).grows().padding(14.dp), Arrangement.spacedBy(12.dp)) {
            if (stage.hasKey && !changing) {
                val trouble = troubleWith(d)
                Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(9.dp), Alignment.CenterVertically) {
                    Dot(if (trouble.isNotEmpty()) DOWN else if (d.ai.online) UP else MUTED)
                    Say(tr("Key saved"), Type.h3, Modifier.weight(1f), lines = 1)
                    if (trouble.isEmpty()) Say(tr(if (d.ai.online) "Connected" else "Not connected"), color = MUTED, lines = 1) // else the line below tells what is wrong
                }
                KeyStatus(stage, trouble.ifEmpty { tr("{0} reads the news with it", modelName(d.ai.modelInUse)) })
                Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
                    val part = Modifier.weight(1f)
                    Button(tr(if (stage.busy == "key") "Testing" else "Test"), part, enabled = stage.busy.isEmpty(), high = 42.dp, pad = 8.dp) { stage.testKey() }
                    Button(tr("Change#key"), part, high = 42.dp, pad = 8.dp) { stage.keySaid = null; changing = true }
                    Button(tr("Remove"), part, high = 42.dp, pad = 8.dp, color = CAREFUL) { stage.ask(Question.UNKEY) }
                }
            } else {
                KeyEntry(stage, key, tr("Paste a key"), tr("It is saved as soon as a test shows that it works")) { key = it }
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    Button(tr("Get a free key"), kind = Kind.PLAIN, high = 40.dp, end = "link", style = Type.bold, pad = 8.dp) { browse(KEY_PAGE) }
                    if (changing) Button(tr("Cancel"), kind = Kind.PLAIN, high = 40.dp, style = Type.bold, pad = 8.dp) { stage.keySaid = null; key = ""; changing = false }
                }
            }
        }
    }
}
