package com.tradebot0.nativeapp

import android.content.res.Configuration
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.tradebot0.nativeapp.ui.Lively
import com.tradebot0.nativeapp.ui.Motion
import com.tradebot0.nativeapp.ui.Screen
import com.tradebot0.nativeapp.ui.Stage

/** The only window of the app. It is never made anew when the phone is turned (see the manifest), so it can hold the arena itself. */
class MainActivity : ComponentActivity() {
    private lateinit var stage: Stage

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        Motion.calm = Settings.Global.getFloat(contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f
        stage = Stage(applicationContext) { finishAndRemoveTask() }
        setContent { Screen(stage) }
        runFast()
        Lively(window.decorView)
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        runFast() // the window may have come to another display
    }

    /**
     * As many pictures a second as the display can show at its resolution. From Android 15 on whatever is drawn asks for them
     * itself (see Screen), and so does the picture (see PictureView).
     */
    @Suppress("DEPRECATION")
    private fun runFast() {
        val display = (if (Build.VERSION.SDK_INT >= 30) display else windowManager.defaultDisplay) ?: return
        val now = display.mode
        val best = display.supportedModes.filter { it.physicalWidth == now.physicalWidth && it.physicalHeight == now.physicalHeight }.maxByOrNull { it.refreshRate } ?: now
        stage.fast = best.refreshRate
        if (Build.VERSION.SDK_INT < 35) window.attributes = window.attributes.apply { preferredDisplayModeId = best.modeId }
    }

    override fun onStart() {
        super.onStart()
        stage.wake()
    }

    override fun onStop() {
        super.onStop()
        stage.sleep()
    }

    override fun onDestroy() {
        super.onDestroy()
        stage.end()
    }
}
