package com.tradebot0.nativeapp.data

import java.math.BigDecimal

/*
 * JSON as plain values: Map, List, String, Double, Boolean and null. Small, and without Android, so that everything that
 * reads or writes it can be tested on the PC. What comes from the network is untrusted: at() and the like never throw.
 */
object Json {
    class Broken(message: String) : Exception(message)

    fun parse(text: String): Any? = Reader(text).whole()

    fun write(value: Any?): String = StringBuilder().also { write(value, it) }.toString()

    private fun write(value: Any?, out: StringBuilder) {
        when (value) {
            null -> out.append("null")
            is String -> quote(value, out)
            is Boolean, is Int, is Long -> out.append(value)
            is Double -> if (value.isNaN() || value.isInfinite()) out.append("null") else out.append(value)
            is BigDecimal -> quote(value.toPlainString(), out) // as text, so that not a cent is lost
            is Enum<*> -> quote(value.name, out)
            is Map<*, *> -> value.entries.joinTo(out, ",", "{", "}") { (k, v) -> StringBuilder().also { quote(k.toString(), it); it.append(':'); write(v, it) } }
            is Iterable<*> -> value.joinTo(out, ",", "[", "]") { v -> StringBuilder().also { write(v, it) } }
            else -> error("Not JSON: ${value::class}")
        }
    }

    private fun quote(text: String, out: StringBuilder) {
        out.append('"')
        for (c in text) when {
            c == '"' || c == '\\' -> out.append('\\').append(c)
            c == '\n' -> out.append("\\n")
            c < ' ' || c == '\u2028' || c == '\u2029' -> out.append("\\u").append(c.code.toString(16).padStart(4, '0'))
            else -> out.append(c)
        }
        out.append('"')
    }

    private class Reader(val s: String) {
        var i = 0

        fun whole(): Any? = value(0).also { space(); if (i < s.length) fail() }

        fun fail(): Nothing = throw Broken("Not JSON at $i")
        fun space() { while (i < s.length && s[i] <= ' ') i++ }
        fun take(c: Char): Boolean { space(); return (i < s.length && s[i] == c).also { if (it) i++ } }
        fun word(text: String, v: Any?): Any? = if (s.startsWith(text, i)) { i += text.length; v } else fail()

        fun value(depth: Int): Any? {
            space()
            if (i >= s.length || depth > 200) fail()
            return when (s[i]) {
                '{' -> {
                    i++
                    val out = LinkedHashMap<String, Any?>()
                    if (take('}')) return out
                    do { space(); val key = string(); if (!take(':')) fail(); out[key] = value(depth + 1) } while (take(','))
                    if (!take('}')) fail()
                    out
                }
                '[' -> {
                    i++
                    val out = ArrayList<Any?>()
                    if (take(']')) return out
                    do out.add(value(depth + 1)) while (take(','))
                    if (!take(']')) fail()
                    out
                }
                '"' -> string()
                't' -> word("true", true)
                'f' -> word("false", false)
                'n' -> word("null", null)
                else -> {
                    val from = i
                    while (i < s.length && (s[i].isDigit() || s[i] in "+-.eE")) i++
                    s.substring(from, i).toDoubleOrNull() ?: fail()
                }
            }
        }

        fun string(): String {
            if (i >= s.length || s[i] != '"') fail()
            i++
            val out = StringBuilder()
            while (true) {
                if (i >= s.length) fail()
                when (val c = s[i++]) {
                    '"' -> return out.toString()
                    '\\' -> {
                        if (i >= s.length) fail()
                        when (val e = s[i++]) {
                            'n' -> out.append('\n')
                            't' -> out.append('\t')
                            'r' -> out.append('\r')
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000c')
                            'u' -> { if (i + 4 > s.length) fail(); out.append((s.substring(i, i + 4).toIntOrNull(16) ?: fail()).toChar()); i += 4 }
                            else -> out.append(e)
                        }
                    }
                    else -> out.append(c)
                }
            }
        }
    }
}

/** The part of an answer at these keys and places, null when it is not there. */
fun Any?.at(vararg path: Any): Any? = path.fold(this) { v, key ->
    when (key) {
        is Int -> (v as? List<*>)?.getOrNull(key)
        else -> (v as? Map<*, *>)?.get(key)
    }
}

/** A number, also one that was sent as text. */
fun Any?.number(): Double? = when (this) {
    is Number -> toDouble()
    is String -> trim().toDoubleOrNull()
    else -> null
}?.takeIf { !it.isNaN() && !it.isInfinite() }

fun Any?.list(): List<Any?> = this as? List<*> ?: emptyList<Any?>()
fun Any?.text(): String = this as? String ?: ""
