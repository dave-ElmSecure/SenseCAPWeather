package org.davemercer.sensecapweather.models

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Port of ios/SenseCAP_WeatherTests/Models/{Credentials,KeychainStore}Tests.swift, run on a device
 * or emulator against the real Android Keystore, in its own preferences file so it never touches
 * the app's saved credentials.
 */
@RunWith(AndroidJUnit4::class)
class CredentialsStoreTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private fun store() = CredentialsStore(context, PREFS)

    @Before @After fun clear() = store().clear()

    @Test fun roundTripSurvivesNewInstance() {
        val credentials = Credentials("2CF7F1C0ABCDEF01", "id-123", "secret-key")
        store().save(credentials)
        assertEquals(credentials, store().load())
        assertEquals(credentials, store().credentials.value)
    }

    @Test fun clearRemovesEverything() {
        store().save(Credentials("EUI", "id", "key"))
        val s = store()
        s.clear()
        assertNull(s.credentials.value)
        assertNull(store().load())
    }

    @Test fun secretsAreNotStoredInPlainText() {
        store().save(Credentials("EUI", "plain-id", "plain-key"))
        val raw = context.getSharedPreferences(PREFS, 0).all.values.joinToString()
        assertFalse(raw.contains("plain-id"))
        assertFalse(raw.contains("plain-key"))
    }

    private companion object {
        const val PREFS = "credentials_test"
    }
}
