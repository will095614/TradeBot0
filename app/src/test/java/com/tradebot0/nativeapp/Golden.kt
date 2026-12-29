package com.tradebot0.nativeapp

import com.tradebot0.nativeapp.competitors.Candle
import com.tradebot0.nativeapp.data.Json
import com.tradebot0.nativeapp.data.at
import com.tradebot0.nativeapp.data.list
import com.tradebot0.nativeapp.data.number
import org.junit.Assert.assertEquals
import java.util.zip.GZIPInputStream
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * What the Windows version does on made-up markets, written down by tools/make_golden.py. The tests that use it ask that
 * this app comes to the same trades, balances and decisions.
 */
object Golden {
    val all: Any? by lazy { Json.parse(GZIPInputStream(Golden::class.java.getResourceAsStream("/golden.json.gz")!!).readBytes().toString(Charsets.UTF_8)) }

    const val DAY = 1_767_225_600.0 // 2026-01-01T00:00:00Z

    /** Candles as the engine keeps them. Each opens at the previous close. */
    fun rows(closes: List<Double>, start: Double = DAY, step: Int = 900, wick: Double = 1.0): List<Candle> {
        var before = closes[0]
        return closes.mapIndexed { i, c -> Candle(start + i * step, before, max(before, c) + wick, min(before, c) - wick, c).also { before = c } }
    }

    fun market(closes: Any?) = rows(closes.list().map { it.number()!! / 100.0 }, wick = 3.0)
    val market by lazy { market(all.at("closes")) }
}

fun Any?.num(vararg path: Any): Double = at(*path).number()!!
fun Any?.str(vararg path: Any): String = at(*path) as String
fun Any?.genes(name: String): Map<String, Double> = (at(name) as Map<*, *>).entries.associate { (k, v) -> k.toString() to v.number()!! }

/** Equal but for the last digits, in which two ways to add up the same numbers may differ. */
fun near(what: String, expected: Double, actual: Double) = assertEquals(what, expected, actual, 1e-9 * max(1.0, abs(expected)))
