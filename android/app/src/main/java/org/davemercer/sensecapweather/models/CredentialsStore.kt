package org.davemercer.sensecapweather.models

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Encrypts small strings with an AES-GCM key that lives in the Android Keystore and never leaves
 * it — the Android counterpart of the iOS Keychain wrapper (KeychainStore.swift).
 * Output is Base64 of (12-byte IV ‖ ciphertext+tag).
 */
object KeystoreCipher {
    /** Keystore alias of the app's credential key. */
    private const val ALIAS = "sensecap_credentials"

    /** The Keystore provider name. */
    private const val PROVIDER = "AndroidKeyStore"

    /** Cipher transformation. */
    private const val TRANSFORMATION = "AES/GCM/NoPadding"

    /** GCM IV length, bytes. */
    private const val IV_BYTES = 12

    /** GCM tag length, bits. */
    private const val TAG_BITS = 128

    /**
     * The key, created on first use. Synchronized so the widget worker and the UI can't both find
     * it missing and each generate one (the second would replace the key the first encrypted with).
     * @return the app's AES-256 Keystore key; its bytes never leave the Keystore.
     */
    @Synchronized
    private fun key(): SecretKey {
        val store = KeyStore.getInstance(PROVIDER).apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER)
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return generator.generateKey()
    }

    /**
     * @param plain the text to protect.
     * @return Base64(IV ‖ ciphertext).
     */
    fun encrypt(plain: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION).apply { init(Cipher.ENCRYPT_MODE, key()) }
        val sealed = cipher.iv + cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(sealed, Base64.NO_WRAP)
    }

    /**
     * @param sealed a value from [encrypt].
     * @return the plain text, or null when it can't be decrypted (e.g. the key was lost on reinstall).
     */
    fun decrypt(sealed: String): String? = runCatching {
        val bytes = Base64.decode(sealed, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(TAG_BITS, bytes, 0, IV_BYTES))
        String(cipher.doFinal(bytes, IV_BYTES, bytes.size - IV_BYTES), Charsets.UTF_8)
    }.getOrNull()
}

/**
 * Saves and loads the station's credentials: the Device EUI in plain preferences (not secret), the
 * API ID and key encrypted with [KeystoreCipher]. Port of the Swift `CredentialsStore`.
 * @param context any context.
 * @param prefsName the preferences file (tests use their own).
 */
class CredentialsStore(context: Context, prefsName: String = PREFS_NAME) {
    private val prefs = context.applicationContext.getSharedPreferences(prefsName, Context.MODE_PRIVATE)
    private val state = MutableStateFlow(load())

    /** The saved credentials, or null before onboarding / after a reset. */
    val credentials: StateFlow<Credentials?> = state

    /** @return the saved credentials, or null when any part is missing or can't be decrypted. */
    fun load(): Credentials? {
        val eui = prefs.getString(KEY_EUI, null)?.takeIf { it.isNotEmpty() } ?: return null
        val id = prefs.getString(KEY_API_ID, null)?.let(KeystoreCipher::decrypt)?.takeIf { it.isNotEmpty() } ?: return null
        val key = prefs.getString(KEY_API_KEY, null)?.let(KeystoreCipher::decrypt)?.takeIf { it.isNotEmpty() } ?: return null
        return Credentials(eui, id, key)
    }

    /** Saves [credentials] and publishes them. */
    fun save(credentials: Credentials) {
        prefs.edit()
            .putString(KEY_EUI, credentials.deviceEUI)
            .putString(KEY_API_ID, KeystoreCipher.encrypt(credentials.apiID))
            .putString(KEY_API_KEY, KeystoreCipher.encrypt(credentials.apiKey))
            .commit()
        state.value = credentials
    }

    /** Removes the credentials (Settings → Change Device / Credentials). */
    fun clear() {
        prefs.edit().clear().commit()
        state.value = null
    }

    private companion object {
        /** The app's credentials preferences file. */
        const val PREFS_NAME = "credentials"
        /** Key of the Device EUI, stored in plain text (16 hex characters; not a secret). */
        const val KEY_EUI = "deviceEUI"

        /** Key of the Application ID, stored as Base64 of IV + AES-GCM ciphertext. */
        const val KEY_API_ID = "apiID"

        /** Key of the API key, stored as Base64 of IV + AES-GCM ciphertext. */
        const val KEY_API_KEY = "apiKey"
    }
}
