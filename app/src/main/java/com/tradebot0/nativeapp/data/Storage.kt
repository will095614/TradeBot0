package com.tradebot0.nativeapp.data

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import com.tradebot0.nativeapp.arena.FillEvent
import com.tradebot0.nativeapp.arena.GenerationRecord
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** What outlasts the app: every trade, every generation, and the session to go on from. After close() it takes nothing more, so that an engine that was replaced can never write over what the new one saves. */
interface Storage {
    /** Writes trades down for good. names: of the seats. */
    fun recordFills(fills: List<FillEvent>, names: Map<String, String>)

    /** The number of the newest trade, 0 when there is none. */
    fun lastFillSeq(): Long

    /** Every trade there ever was, the oldest first, as lines of a CSV file, and how many. */
    fun journal(): Pair<String, Int>
    fun saveGeneration(generation: Int, records: List<GenerationRecord>)
    fun saveSession(snapshot: Map<String, Any?>)

    /** The session that was saved last. null when there is none, or it cannot be read. */
    fun loadSession(): Map<*, *>?
    fun clearSession()
    fun close()
}

const val DB_NAME = "arena_v4.db"

class SqliteStorage(context: Context) : Storage {
    private val helper = object : SQLiteOpenHelper(context, DB_NAME, null, 1) {
        override fun onConfigure(db: SQLiteDatabase) { db.enableWriteAheadLogging() }
        override fun onUpgrade(db: SQLiteDatabase, from: Int, to: Int) = Unit
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL("CREATE TABLE trades (seq INTEGER PRIMARY KEY, ts REAL NOT NULL, seat TEXT NOT NULL, name TEXT NOT NULL, trade TEXT NOT NULL, qty TEXT NOT NULL, price TEXT NOT NULL, entry_price TEXT, result TEXT, fee TEXT NOT NULL, reason TEXT NOT NULL)")
            db.execSQL("CREATE TABLE generations (generation INTEGER PRIMARY KEY, ts REAL NOT NULL, records TEXT NOT NULL)")
            db.execSQL("CREATE TABLE session (id INTEGER PRIMARY KEY, ts REAL NOT NULL, data TEXT NOT NULL)")
        }
    }
    private var closed = false

    @Synchronized
    private fun <T> run(work: (SQLiteDatabase) -> T): T {
        check(!closed) { "The database is closed" }
        val db = helper.writableDatabase
        db.beginTransaction()
        try {
            return work(db).also { db.setTransactionSuccessful() }
        } finally {
            db.endTransaction()
        }
    }

    override fun recordFills(fills: List<FillEvent>, names: Map<String, String>) = run { db ->
        for (f in fills) db.execSQL("INSERT OR REPLACE INTO trades VALUES (?,?,?,?,?,?,?,?,?,?,?)", arrayOf<Any?>(
            f.seq, f.timestamp, f.portfolioId, names[f.portfolioId] ?: f.portfolioId, f.actionLabel, f.qty.toPlainString(), f.price.toPlainString(),
            f.entryPrice?.toPlainString(), if (f.isClosing) f.realizedPnl.toPlainString() else null, f.fee.toPlainString(), f.reason.name,
        ))
    }

    override fun lastFillSeq(): Long = run { db -> db.rawQuery("SELECT MAX(seq) FROM trades", null).use { if (it.moveToFirst() && !it.isNull(0)) it.getLong(0) else 0L } }

    override fun journal(): Pair<String, Int> = run { db ->
        db.rawQuery("SELECT seq, ts, name, trade, qty, price, entry_price, result, fee, reason FROM trades ORDER BY seq", null).use { rows ->
            val time = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
            val out = StringBuilder("number,time,seat,trade,eth,price,entry_price,result_usd,fee_usd,reason\r\n")
            while (rows.moveToNext()) out.append((0 until rows.columnCount).joinToString(",") { if (it == 1) time.format(Date((rows.getDouble(1) * 1000).toLong())) else rows.getString(it) ?: "" }).append("\r\n")
            out.toString() to rows.count
        }
    }

    override fun saveGeneration(generation: Int, records: List<GenerationRecord>) = run { db ->
        val plain = records.map { mapOf("seat" to it.portfolioId, "rank" to it.rank, "roi_pct" to it.roiPct, "max_dd_pct" to it.maxDdPct, "sharpe" to it.sharpe, "fitness" to it.fitness, "changed" to it.plan.changed, "tested" to it.plan.tested, "note" to it.plan.note, "genes" to it.plan.genes) }
        db.execSQL("INSERT OR REPLACE INTO generations VALUES (?,?,?)", arrayOf<Any>(generation, now(), Json.write(plain)))
    }

    override fun saveSession(snapshot: Map<String, Any?>) = run { db -> db.execSQL("INSERT OR REPLACE INTO session VALUES (1,?,?)", arrayOf<Any>(now(), Json.write(snapshot))) }

    override fun loadSession(): Map<*, *>? {
        val text = run { db -> db.rawQuery("SELECT data FROM session WHERE id = 1", null).use { if (it.moveToFirst()) it.getString(0) else null } } ?: return null
        return try { Json.parse(text) as? Map<*, *> } catch (_: Json.Broken) { null }
    }

    override fun clearSession() = run { db -> db.execSQL("DELETE FROM session") }

    @Synchronized
    override fun close() {
        closed = true
        helper.close()
    }
}
