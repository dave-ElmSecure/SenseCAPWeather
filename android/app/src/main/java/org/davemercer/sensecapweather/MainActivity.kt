package org.davemercer.sensecapweather

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import org.davemercer.sensecapweather.ui.HomeScreen
import org.davemercer.sensecapweather.ui.OnboardingScreen
import org.davemercer.sensecapweather.ui.SenseCAPTheme

/**
 * The app's only activity: onboarding until credentials are saved, then the three-page home
 * screen — the same switch the iOS app's `SenseCAP_WeatherApp` makes.
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val app = application as SenseCAPApplication
        setContent {
            val theme by app.settings.theme.collectAsStateWithLifecycle()
            val credentials by app.credentials.credentials.collectAsStateWithLifecycle()
            SenseCAPTheme(theme) {
                if (credentials == null) OnboardingScreen() else HomeScreen()
            }
        }
    }
}
