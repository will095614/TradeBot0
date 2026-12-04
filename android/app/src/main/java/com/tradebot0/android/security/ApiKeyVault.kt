package com.tradebot0.android.security

import android.content.Context
import android.util.Base64
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.google.crypto.tink.Aead
import com.google.crypto.tink.KeyTemplates
import com.google.crypto.tink.aead.AeadConfig
import com.google.crypto.tink.integration.android.AndroidKeysetManager
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.nio.charset.StandardCharsets
import java.security.GeneralSecurityException

private val Context.tb0VaultDataStore by preferencesDataStore(name = "tb0_vault")

class ApiKeyVault(private val context: Context) {
    companion object {
        private const val KEYSET_PREF_FILE = "tb0_keyset_prefs"
        private const val MASTER_KEY_URI = "android-keystore://tb0_gemini_master_key"
        private const val KEYSET_NAME = "tb0_master_keyset"
        private val KEY_CIPHERTEXT = stringPreferencesKey("gemini_api_key_b64")
        private val ASSOCIATED_DATA = "tradebot0-gemini-v1".toByteArray(StandardCharsets.UTF_8)
    }

    private val mutex = Mutex()

    @Volatile
    var wasCorrupted: Boolean = false
        private set

    fun consumeCorruptionNotice(): Boolean {
        val flag = wasCorrupted
        wasCorrupted = false
        return flag
    }

    init {
        AeadConfig.register()
    }

    private fun buildAead(): Aead {
        val handle = AndroidKeysetManager.Builder()
            .withSharedPref(context, KEYSET_NAME, KEYSET_PREF_FILE)
            .withKeyTemplate(KeyTemplates.get("AES256_GCM"))
            .withMasterKeyUri(MASTER_KEY_URI)
            .build()
            .keysetHandle
        return handle.getPrimitive(Aead::class.java)
    }

    private suspend fun resetCorruptedStore() {
        wasCorrupted = true
        runCatching {
            context.getSharedPreferences(KEYSET_PREF_FILE, Context.MODE_PRIVATE)
                .edit()
                .clear()
                .apply()
        }
        runCatching {
            context.tb0VaultDataStore.edit { it.remove(KEY_CIPHERTEXT) }
        }
    }

    suspend fun loadApiKey(): String = withContext(Dispatchers.IO) {
        mutex.withLock {
            val b64 = runCatching {
                context.tb0VaultDataStore.data.first()[KEY_CIPHERTEXT]
            }.getOrNull().orEmpty()
            if (b64.isBlank()) return@withLock ""

            try {
                val cipher = Base64.decode(b64, Base64.NO_WRAP)
                val plain = buildAead().decrypt(cipher, ASSOCIATED_DATA)
                String(plain, StandardCharsets.UTF_8)
            } catch (_: GeneralSecurityException) {
                resetCorruptedStore()
                ""
            } catch (_: Exception) {
                resetCorruptedStore()
                ""
            }
        }
    }

    suspend fun saveApiKey(rawKey: String): Boolean = withContext(Dispatchers.IO) {
        mutex.withLock {
            val cleaned = rawKey.trim()
            if (cleaned.isEmpty()) {
                return@withLock runCatching {
                    context.tb0VaultDataStore.edit { it.remove(KEY_CIPHERTEXT) }
                    wasCorrupted = false
                    true
                }.getOrDefault(false)
            }
            try {
                val cipher = buildAead().encrypt(cleaned.toByteArray(StandardCharsets.UTF_8), ASSOCIATED_DATA)
                val b64 = Base64.encodeToString(cipher, Base64.NO_WRAP)
                context.tb0VaultDataStore.edit { prefs ->
                    prefs[KEY_CIPHERTEXT] = b64
                }
                wasCorrupted = false
                true
            } catch (_: GeneralSecurityException) {
                resetCorruptedStore()
                try {
                    val cipher = buildAead().encrypt(cleaned.toByteArray(StandardCharsets.UTF_8), ASSOCIATED_DATA)
                    val b64 = Base64.encodeToString(cipher, Base64.NO_WRAP)
                    context.tb0VaultDataStore.edit { prefs ->
                        prefs[KEY_CIPHERTEXT] = b64
                    }
                    wasCorrupted = false
                    true
                } catch (_: Exception) {
                    false
                }
            } catch (_: Exception) {
                false
            }
        }
    }
}
