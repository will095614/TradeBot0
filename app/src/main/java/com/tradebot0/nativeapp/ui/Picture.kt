package com.tradebot0.nativeapp.ui

import android.content.Context
import android.graphics.PixelFormat
import android.opengl.GLES30.*
import android.opengl.GLSurfaceView
import android.os.Build
import android.util.Log
import android.view.Surface
import android.view.SurfaceHolder
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.FloatBuffer
import javax.microedition.khronos.egl.EGLConfig
import javax.microedition.khronos.opengles.GL10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/*
 * The picture behind the app: sky, chart and glass, drawn by the graphics chip.
 *
 * Layers draw backdrops and boxes with a Pen. The result is blurred once, for all panes together, and each pane then bends
 * and frosts what lies behind it. So glass costs the same whether there is one pane or ten, and nothing at all while the
 * picture stays the same. All lengths are in dp; the shaders are those of the Windows version.
 */

/** A colour as four numbers from 0 to 1: '#RRGGBB' or '#RRGGBBAA'. */
typealias Ink = FloatArray

private val inks = HashMap<String, Ink>()
fun rgba(hex: String): Ink = inks.getOrPut(hex) { FloatArray(4) { i -> if (hex.length > 1 + i * 2) hex.substring(1 + i * 2, 3 + i * 2).toInt(16) / 255f else 1f } }

/** A colour on the way from one to another. */
fun blend(a: Ink, b: Ink, share: Float): Ink = FloatArray(4) { a[it] + (b[it] - a[it]) * share }
fun blend(a: String, b: String, share: Float): Ink = blend(rgba(a), rgba(b), share)

/** What a pane is made of: width of the round rim, thickness and frost, and the colour of the glass. */
class Glass(val rim: Float, val thick: Float, val frost: Float, tint: String) { val tint = rgba(tint) }

/** Everything the graphics chip needs for one picture. */
class Frame(val w: Float, val h: Float, val columns: Int) {
    class Step(val program: String, val values: Map<String, FloatArray>?, val boxes: FloatArray?)
    val steps = ArrayList<Step>()
    var table: FloatArray? = null
    var wave: FloatArray? = null
    var shake = floatArrayOf(0f, 0f)
    var glare = floatArrayOf(0f, 0f)
    var gild = floatArrayOf(1f, 1f, 1f)
    var panes = FloatArray(0) // 13 numbers each: place and size, tint, radius, rim, thickness, frost, share
    var above: FloatArray? = null
}

/** What a layer draws with. */
class Pen(val frame: Frame) {
    val w get() = frame.w
    val h get() = frame.h
    val columns get() = frame.columns
    private var boxes = FloatArray(12 * 256)
    private var count = 0
    private var lifted = -1 // the boxes above the glass start here

    /** Seconds, for water that flows: whoever asks is drawn again and again. */
    val time: Float get() { Motion.flow(); return (Motion.shown() % 5_000_000 / 1000).toFloat() }

    /** A backdrop over everything drawn before. share: how much of it shows. */
    fun back(name: String, values: Map<String, FloatArray>, share: Float = 1f) {
        flush()
        lifted = -1
        frame.steps += Frame.Step(name, values + ("share" to floatArrayOf(share)), null)
    }

    /** Heights of the curves for the chart: five rows, one number for each column of the picture. */
    fun table(numbers: FloatArray) { frame.table = numbers.copyOf() }

    fun box(x: Float, y: Float, w: Float, h: Float, color: Ink, alpha: Float = 1f, radius: Float = 0f, kind: Float = 0f) {
        if (count * 12 == boxes.size) boxes = boxes.copyOf(count * 24)
        val at = count++ * 12
        boxes[at] = x; boxes[at + 1] = y; boxes[at + 2] = w; boxes[at + 3] = h
        color.copyInto(boxes, at + 4)
        boxes[at + 7] = color[3] * alpha
        boxes[at + 8] = radius
        boxes[at + 9] = kind
    }

    fun dashes(x: Float, y: Float, w: Float, h: Float, color: Ink, alpha: Float) = box(x, y, w, h, color, alpha, 0f, 1f)

    /** A soft light around a point. */
    fun light(x: Float, y: Float, w: Float, h: Float, color: Ink, alpha: Float) = box(x - w, y - h, w * 2, h * 2, color, alpha, 0f, 3f)

    /** A wave runs through everything drawn so far: its centre, how far it is, its height, and a shake. */
    fun wave(x: Float, y: Float, far: Float, height: Float, shakeX: Float = 0f, shakeY: Float = 0f) {
        frame.wave = floatArrayOf(x, y, far, height)
        frame.shake = floatArrayOf(shakeX, shakeY)
    }

    /** Where the sun stands and what colour it has: the edges of the glass catch it. */
    fun sun(x: Float, y: Float, color: Ink) { frame.glare = floatArrayOf(x, y); frame.gild = color.copyOf(3) }

    /** Whatever follows, from the first call on, lies on top of the glass. */
    fun above() { if (lifted < 0) lifted = count }

    private fun flush(until: Int = count) {
        if (until > 0) frame.steps += Frame.Step("box", null, boxes.copyOf(until * 12))
        boxes.copyInto(boxes, 0, until * 12, count * 12)
        count -= until
    }

    fun finish(): Frame {
        if (lifted >= 0) flush(lifted) else flush()
        if (count > 0) frame.above = boxes.copyOf(count * 12)
        return frame
    }
}

/** Shows the newest frame. It draws only when there is a new one. */
class PictureView(context: Context) : GLSurfaceView(context) {
    private val painter = Painter()

    init {
        setEGLContextClientVersion(3)
        setEGLConfigChooser(8, 8, 8, 0, 0, 0)
        holder.setFormat(PixelFormat.OPAQUE)
        preserveEGLContextOnPause = true
        setRenderer(painter)
        renderMode = RENDERMODE_WHEN_DIRTY
    }

    /** Pixels of the display per dp. It changes while the app runs: with the size of everything in Android's settings, or on the other screen of a folding phone. */
    var density = 0f
        set(v) { if (v != field) { field = v; fit(width, height) } }

    /** How many pixels the picture has per dp. More than two are not seen on glass and candles, but cost much. */
    private val sharp get() = min(2f, density)

    private fun fit(w: Int, h: Int) { if (w > 0 && h > 0 && density > 0) holder.setFixedSize((w / density * sharp).roundToInt(), (h / density * sharp).roundToInt()) }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        fit(w, h)
    }

    /** So many pictures a second the picture asks for. The display runs slower again by itself while nothing moves. */
    var fast = 0f
        set(v) { if (v != field) { field = v; ask() } }

    private fun ask() {
        val surface = holder.surface
        if (Build.VERSION.SDK_INT >= 30 && fast > 0 && surface.isValid) try { surface.setFrameRate(fast, Surface.FRAME_RATE_COMPATIBILITY_DEFAULT) } catch (_: IllegalStateException) { } // it went away just now
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, w: Int, h: Int) {
        super.surfaceChanged(holder, format, w, h)
        ask()
    }

    fun columns(widthDp: Float) = (widthDp * sharp).roundToInt()

    private var late = 0f // the share of the last pictures that found the one before still waiting

    fun show(frame: Frame) {
        late += ((if (painter.frame !== painter.taken) 1 else 0) - late) / 30
        if (late > 0.5f) Motion.slow = true
        painter.frame = frame
        requestRender()
    }
}

private class Painter : GLSurfaceView.Renderer {
    @Volatile var frame: Frame? = null
    @Volatile var taken: Frame? = null // the newest one that it began to draw

    private class Program(val id: Int) { val places = HashMap<String, Int>() }

    private val programs = HashMap<String, Program>()
    private var wide = 0
    private var high = 0
    private var scene = 0
    private var target = 0
    private var tableTexture = 0
    private var tableWidth = 0
    private var buffer = 0
    private var numbers: FloatBuffer = floats(12 * 512)
    private var broken = false

    private fun floats(size: Int): FloatBuffer = ByteBuffer.allocateDirect(size * 4).order(ByteOrder.nativeOrder()).asFloatBuffer()

    private fun put(values: FloatArray): FloatBuffer {
        if (numbers.capacity() < values.size) numbers = floats(values.size * 2)
        numbers.clear()
        numbers.put(values).flip()
        return numbers
    }

    private fun program(vertex: String, fragment: String): Program {
        val id = glCreateProgram()
        for ((kind, text) in listOf(GL_VERTEX_SHADER to vertex, GL_FRAGMENT_SHADER to Shaders.HEAD + fragment)) {
            val shader = glCreateShader(kind)
            glShaderSource(shader, text)
            glCompileShader(shader)
            glAttachShader(id, shader)
            glDeleteShader(shader)
        }
        glLinkProgram(id)
        val ok = IntArray(1)
        glGetProgramiv(id, GL_LINK_STATUS, ok, 0)
        check(ok[0] == GL_TRUE) { "The picture cannot be drawn: " + glGetProgramInfoLog(id) }
        return Program(id)
    }

    override fun onSurfaceCreated(gl: GL10?, config: EGLConfig?) {
        programs.clear()
        wide = 0
        tableWidth = 0
        broken = try {
            programs["box"] = program(Shaders.BOX_AT, Shaders.BOX)
            programs["pane"] = program(Shaders.PANE_AT, Shaders.PANE)
            programs["wave"] = program(Shaders.WHOLE, Shaders.WAVE)
            programs["arena"] = program(Shaders.WHOLE, Shaders.ARENA)
            programs["dawn"] = program(Shaders.WHOLE, Shaders.DAWN)
            false
        } catch (e: IllegalStateException) {
            Log.e("TradeBot0", e.message ?: "The picture cannot be drawn")
            true
        }
        val made = IntArray(3)
        glGenTextures(3, made, 0)
        scene = made[0]
        tableTexture = made[1]
        texture(GL_TEXTURE1, tableTexture, GL_NEAREST, GL_NEAREST)
        texture(GL_TEXTURE3, made[2], GL_NEAREST, GL_NEAREST)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_R32F, DAY.size / 4, 4, 0, GL_RED, GL_FLOAT, put(DAY))
        glGenFramebuffers(1, made, 0)
        target = made[0]
        glGenBuffers(1, made, 0)
        buffer = made[0]
        glDisable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA)
    }

    private fun texture(unit: Int, id: Int, small: Int, large: Int) {
        glActiveTexture(unit)
        glBindTexture(GL_TEXTURE_2D, id)
        for ((name, v) in listOf(GL_TEXTURE_MIN_FILTER to small, GL_TEXTURE_MAG_FILTER to large, GL_TEXTURE_WRAP_S to GL_CLAMP_TO_EDGE, GL_TEXTURE_WRAP_T to GL_CLAMP_TO_EDGE)) glTexParameteri(GL_TEXTURE_2D, name, v)
    }

    override fun onSurfaceChanged(gl: GL10?, width: Int, height: Int) {
        if (width == wide && height == high) return
        wide = width
        high = height
        // A new size needs a new texture. One that is only given another size keeps its smaller copies in the old one, and
        // some chips (Mali) then draw nothing into it: the whole picture stayed black once the phone was turned.
        val made = intArrayOf(scene)
        glDeleteTextures(1, made, 0)
        glGenTextures(1, made, 0)
        scene = made[0]
        texture(GL_TEXTURE0, scene, GL_LINEAR_MIPMAP_LINEAR, GL_LINEAR)
        glTexStorage2D(GL_TEXTURE_2D, 32 - Integer.numberOfLeadingZeros(max(wide, high)), GL_RGBA8, wide, high)
        glBindFramebuffer(GL_FRAMEBUFFER, target)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, scene, 0)
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) Log.e("TradeBot0", "Nothing can be drawn at $wide x $high")
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
    }

    private fun use(name: String, f: Frame, values: Map<String, FloatArray> = emptyMap()) {
        val p = programs.getValue(name)
        glUseProgram(p.id)
        fun at(key: String) = p.places.getOrPut(key) { glGetUniformLocation(p.id, key) }
        glUniform1i(at("scene"), 0)
        glUniform1i(at("table"), 1)
        glUniform1i(at("day"), 3)
        for ((key, v) in values + mapOf("size" to floatArrayOf(f.w, f.h), "sharp" to floatArrayOf(high / f.h))) when (v.size) {
            1 -> glUniform1f(at(key), v[0])
            2 -> glUniform2fv(at(key), 1, v, 0)
            3 -> glUniform3fv(at(key), 1, v, 0)
            else -> glUniform4fv(at(key), v.size / 4, v, 0)
        }
    }

    /** Draws many of one kind: sizes says how many numbers go into each input of the program. */
    private fun many(values: FloatArray, vararg sizes: Int) {
        val stride = sizes.sum()
        glBindBuffer(GL_ARRAY_BUFFER, buffer)
        glBufferData(GL_ARRAY_BUFFER, values.size * 4, put(values), GL_STREAM_DRAW)
        var from = 0
        sizes.forEachIndexed { i, n ->
            glEnableVertexAttribArray(i)
            glVertexAttribPointer(i, n, GL_FLOAT, false, stride * 4, from * 4)
            glVertexAttribDivisor(i, 1)
            from += n
        }
        glDrawArraysInstanced(GL_TRIANGLE_STRIP, 0, 4, values.size / stride)
        sizes.indices.forEach { glDisableVertexAttribArray(it) }
    }

    override fun onDrawFrame(gl: GL10?) {
        val f = frame
        taken = f
        if (f == null || broken) {
            glClearColor(0.133f, 0.212f, 0.29f, 1f)
            glClear(GL_COLOR_BUFFER_BIT)
            return
        }
        f.table?.let { t ->
            glActiveTexture(GL_TEXTURE1)
            if (tableWidth == f.columns) glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, f.columns, 5, GL_RED, GL_FLOAT, put(t))
            else glTexImage2D(GL_TEXTURE_2D, 0, GL_R32F, f.columns, 5, 0, GL_RED, GL_FLOAT, put(t))
            tableWidth = f.columns
        }
        glBindFramebuffer(GL_FRAMEBUFFER, target)
        glViewport(0, 0, wide, high)
        for (step in f.steps) {
            use(step.program, f, step.values ?: emptyMap())
            if (step.boxes != null) many(step.boxes, 4, 4, 4) else glDrawArrays(GL_TRIANGLES, 0, 3)
        }
        glActiveTexture(GL_TEXTURE0)
        glGenerateMipmap(GL_TEXTURE_2D)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        glViewport(0, 0, wide, high)
        use("wave", f, mapOf("wave" to (f.wave ?: FloatArray(4)), "shake" to f.shake))
        glDrawArrays(GL_TRIANGLES, 0, 3)
        if (f.panes.isNotEmpty()) {
            use("pane", f, mapOf("glare" to f.glare, "gild" to f.gild))
            many(f.panes, 4, 4, 4, 1)
        }
        f.above?.let { use("box", f); many(it, 4, 4, 4) }
    }
}

/** The day of the chart on the water, always the same one: rows of open, close, high and low. */
val DAY: FloatArray = run {
    var seed = 23L
    fun next(): Double { seed = seed * 16807 % 2147483647; return seed / 2147483647.0 }
    val count = 38
    val day = FloatArray(count * 4)
    var at = 0.0
    for (i in 0 until count) {
        val open = at
        val step = (next() - 0.5) * 1.2 - at * 0.7
        at = max(-0.7, min(0.7, open + Math.signum(step) * max(0.2, Math.abs(step))))
        day[i] = open.toFloat()
        day[count + i] = at.toFloat()
        day[2 * count + i] = (max(open, at) + 0.05 + next() * 0.24).toFloat()
        day[3 * count + i] = (min(open, at) - 0.05 - next() * 0.24).toFloat()
    }
    day
}

/** Where the sun rises: height of the horizon, place of the sun, its radius, and how far it climbs. */
class Sunrise(val sea: Float, val x: Float, val r: Float, val climb: Float)

/**
 * Sky, sea and sun: the way in. The sun stands as high as the work is done: up runs from 0 to 1. cool turns daylight into
 * the dark look, and done says how much of the chart on the water shines, from the horizon on.
 */
fun sunrise(pen: Pen, at: Sunrise, up: Float, cool: Float, share: Float, done: Float) {
    val y = at.sea + at.r - up * (at.climb + at.r)
    val night = max(0.78f * (1 - up), cool)
    val strong = 0.55f + 0.45f * up
    val time = pen.time
    val risen = max(0f, min(1f, (at.sea + at.r - y) / (2 * at.r)))
    pen.sun(at.x, y, blend("#FFD9A6", "#CFDDFB", cool))
    fun colors(part: Float, vararg pairs: Triple<String, String, Float>) = pairs.flatMap { (day, dark, a) -> blend(day, dark, part).toList().take(3) + a }.toFloatArray()
    pen.back("dawn", mapOf(
        "sky" to colors(night, Triple("#1E3750", "#142638", 1f), Triple("#3E6280", "#24405A", 1f), Triple("#7E93A6", "#46607A", 1f), Triple("#7E93A6", "#46607A", 1f)),
        "deep" to colors(night, Triple("#155A6C", "#0F3242", 1f)),
        "light" to colors(cool, Triple("#FFF6E2", "#F7FAFF", 1f), Triple("#FFBE7E", "#B4C8EE", 0.9f * strong), Triple("#E8875A", "#6A8CCB", 0.6f * strong), Triple("#EE9A7C", "#6C8AC0", 0.62f * strong)),
        "sun" to floatArrayOf(at.x, y, at.r, risen), "trail" to floatArrayOf(done, risen, time), "water" to floatArrayOf(at.sea, time),
    ), share)
}
