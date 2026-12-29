package com.tradebot0.nativeapp.intelligence

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/*
 * What the user chose. The Gemini key is stored only in encrypted form: Android keeps the secret for it in its Keystore,
 * where no app can read it. When that fails, the key is not saved at all; and a key that cannot be decrypted at the
 * moment is never overwritten by saving something else.
 */

/** Offered in Settings: id, name, what it is. The first is the default; the last is light and takes over while the free requests of the chosen one are used up. */
val GEMINI_MODELS = listOf(
    Triple("gemini-helium", "Gemini Helium", "Default"),
    Triple("gemini-4-hydrogen", "Gemini 4 Hydrogen", "The one before"),
    Triple("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "Fastest"),
)
val DEFAULT_MODEL = GEMINI_MODELS.first().first
val LIGHT_MODEL = GEMINI_MODELS.last().first
fun modelName(id: String) = GEMINI_MODELS.firstOrNull { it.first == id }?.second ?: id

val LANGUAGES = listOf("en" to "English", "zh-Hant" to "繁體中文", "zh-Hans" to "简体中文")

/** How the app looks and behaves. */
data class Look(
    val language: String = "en", // of the app, and of the news once Gemini has read them
    val sky: String = "auto", // background: "auto" as the sun stands, "light" by day, or "dark" at night
    val compete: Boolean = false, // rank the user's seat among the bots; off until they join
    val seated: Boolean = false, // the user has joined once. From then on the seat is theirs, ranked or not
    val averages: Boolean = true,
    val fitOrders: Boolean = false, // price scale includes every stop and target
    val fitTicket: Boolean = true, // the same next to an order, for its own stop and target
    val candleMinutes: Int = 1,
)

/** A key as it was meant, without the spaces, quotes and line breaks that come along when it is pasted. */
fun cleanKey(raw: String): String = raw.filter { it >= ' ' && it != '\u007f' }.trim().trim('\'', '"').trim()

class Settings(context: Context) {
    private val prefs = context.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    val isSetUp: Boolean get() = prefs.getBoolean("set_up", false)
    fun finishSetup() = prefs.edit().putBoolean("set_up", true).commit()

    var model: String
        get() = prefs.getString("model", null)?.takeIf { id -> GEMINI_MODELS.any { it.first == id } } ?: DEFAULT_MODEL
        set(id) { prefs.edit().putString("model", id).apply() }

    var preloadArticles: Boolean
        get() = prefs.getBoolean("preload_articles", true)
        set(on) { prefs.edit().putBoolean("preload_articles", on).apply() }

    /** The commands that were found last, the newest first. */
    var recent: List<String>
        get() = prefs.getString("recent", null)?.split(' ')?.filter { it.isNotEmpty() } ?: emptyList()
        set(ids) { prefs.edit().putString("recent", ids.joinToString(" ")).apply() }

    var look: Look
        get() = Look().let { d ->
            Look(
                language = prefs.getString("language", null)?.takeIf { id -> LANGUAGES.any { it.first == id } } ?: d.language,
                sky = prefs.getString("sky", null)?.takeIf { it in setOf("auto", "light", "dark") } ?: d.sky,
                compete = prefs.getBoolean("compete", d.compete),
                seated = prefs.getBoolean("seated", prefs.getBoolean("compete", d.seated)),
                averages = prefs.getBoolean("averages", d.averages),
                fitOrders = prefs.getBoolean("fit_orders", d.fitOrders),
                fitTicket = prefs.getBoolean("fit_ticket", d.fitTicket),
                candleMinutes = prefs.getInt("candle_minutes", d.candleMinutes).takeIf { it in setOf(1, 5, 15) } ?: d.candleMinutes,
            )
        }
        set(v) {
            prefs.edit().putString("language", v.language).putString("sky", v.sky).putBoolean("compete", v.compete).putBoolean("seated", v.seated).putBoolean("averages", v.averages)
                .putBoolean("fit_orders", v.fitOrders).putBoolean("fit_ticket", v.fitTicket).putInt("candle_minutes", v.candleMinutes).apply()
        }

    // --- The key --------------------------------------------------------------------------------

    val hasKey: Boolean get() = prefs.contains("gemini_key")

    /** The key itself, "" when there is none or it cannot be read now. */
    fun readKey(): String {
        val stored = prefs.getString("gemini_key", null) ?: return ""
        return try {
            val bytes = Base64.decode(stored.removePrefix(PREFIX), Base64.NO_WRAP)
            val cipher = Cipher.getInstance(CIPHER)
            cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, bytes, 0, IV))
            cleanKey(String(cipher.doFinal(bytes, IV, bytes.size - IV), Charsets.UTF_8))
        } catch (_: GeneralSecurityException) { "" } catch (_: IllegalArgumentException) { "" } catch (_: IndexOutOfBoundsException) { "" }
    }

    /** Saves the key; an empty one removes it. Returns null, or the reason for the user why it was not saved. */
    fun writeKey(raw: String): String? {
        val key = cleanKey(raw)
        val edit = prefs.edit()
        if (key.isEmpty()) edit.remove("gemini_key") else try {
            val cipher = Cipher.getInstance(CIPHER)
            cipher.init(Cipher.ENCRYPT_MODE, secret())
            edit.putString("gemini_key", PREFIX + Base64.encodeToString(cipher.iv + cipher.doFinal(key.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP))
        } catch (_: GeneralSecurityException) {
            return "Android could not encrypt the key, so it was not saved. Try again"
        }
        return if (edit.commit()) null else "The settings could not be saved. Try again"
    }

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
            generateKey()
        }
    }

    /** Forgets everything, the secret of the key included. True when nothing was left. */
    fun wipe(): Boolean {
        val gone = prefs.edit().clear().commit()
        try { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS) } catch (_: GeneralSecurityException) { }
        return gone && prefs.all.isEmpty()
    }

    companion object {
        const val FILE = "settings"
        private const val ALIAS = "tradebot0.gemini"
        private const val PREFIX = "keystore:v1:"
        private const val CIPHER = "AES/GCM/NoPadding"
        private const val IV = 12
    }
}
