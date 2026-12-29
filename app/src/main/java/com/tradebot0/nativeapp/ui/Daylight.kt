package com.tradebot0.nativeapp.ui

import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * Where the sun stands, for the background that follows it. All of it is worked out on this phone: the place is the city of
 * its time zone, so no location is asked for and nothing is sent. zones: every time zone with its latitude and longitude,
 * from the tz database (public domain).
 */
class Daylight(zones: String) {
    private val cities = zones.lines().filter { it.isNotBlank() }.associate { line -> line.split(' ').let { (name, lat, lon) -> name to (lat.toDouble() to lon.toDouble()) } }

    private class Place(val city: String, val lat: Double, val lon: Double)

    /** A zone without a city, such as UTC, counts as its place on the equator: light from six to six. */
    private fun place(zone: TimeZone): Place {
        val (lat, lon) = cities[zone.id] ?: return Place("", 0.0, zone.rawOffset / 3_600_000.0 * 15)
        return Place(zone.id.substringAfterLast('/').replace('_', ' '), lat, lon)
    }

    /** Height of the sun above the horizon in degrees, to about a hundredth (Astronomical Almanac). */
    private fun height(time: Long, at: Place): Double {
        val rad = Math.PI / 180
        val days = time / 86_400_000.0 - 10957.5
        val anomaly = (357.528 + 0.9856003 * days) * rad
        val along = (280.46 + 0.9856474 * days + 1.915 * sin(anomaly) + 0.02 * sin(2 * anomaly)) * rad
        val tilt = 23.439 * rad
        val north = asin(sin(tilt) * sin(along))
        val east = atan2(cos(tilt) * sin(along), cos(along))
        val turned = (280.46062 + 360.98564737 * days + at.lon) * rad - east
        return asin(sin(at.lat * rad) * sin(north) + cos(at.lat * rad) * cos(north) * cos(turned)) / rad
    }

    private var known = -1L
    private var dark = 0f

    /** 0 by day, 1 at night, and in between while it dawns: from 6 degrees below the horizon to 4 above. */
    fun night(now: Long = System.currentTimeMillis(), zone: TimeZone = TimeZone.getDefault()): Float {
        val minute = now / 60_000
        if (minute != known) {
            val share = max(0.0, min(1.0, (4 - height(minute * 60_000, place(zone))) / 10))
            known = minute
            dark = (floor(share * share * (3 - 2 * share) * 100 + 0.5) / 100).toFloat()
        }
        return dark
    }

    /** The city, and when the sun rises and sets there today, "" when it does not, as happens near the poles. */
    class Today(val city: String, val rise: String, val set: String)

    fun today(now: Long = System.currentTimeMillis(), zone: TimeZone = TimeZone.getDefault()): Today {
        val at = place(zone)
        val start = Calendar.getInstance(zone).apply { timeInMillis = now; set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0) }.timeInMillis
        val clock = SimpleDateFormat("HH:mm", Locale.US).apply { timeZone = zone }
        fun below(time: Long) = height(time, at) < HORIZON
        var rise = ""
        var set = ""
        for (from in start until start + 86_400_000 step 600_000) {
            val was = below(from)
            var early = from
            var late = from + 600_000
            if (was == below(late)) continue
            while (late - early > 1000) { val middle = (early + late) / 2; if (below(middle) == was) early = middle else late = middle }
            val time = clock.format(Date(late + 30_000)) // to the nearest minute
            if (was) rise = time else set = time
        }
        return Today(at.city, rise, set)
    }

    private companion object {
        const val HORIZON = -0.833 // the middle of the sun is this low, in degrees, when its upper edge rises or sets
    }
}
