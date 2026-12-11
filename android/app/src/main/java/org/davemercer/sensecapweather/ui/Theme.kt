package org.davemercer.sensecapweather.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import org.davemercer.sensecapweather.models.AppTheme
import org.davemercer.sensecapweather.models.NWSAlertSeverity
import org.davemercer.sensecapweather.models.Severity

/** The accent colour in light mode: the iOS app's AccentColor asset (#2A78D6). */
private val ACCENT_LIGHT = Color(0xFF2A78D6)

/** The accent colour in dark mode: the iOS AccentColor asset's dark variant (#3987E5). */
private val ACCENT_DARK = Color(0xFF3987E5)

/** Light colour scheme: the iOS accent plus pale blue containers (tile icon wells, chips). */
private val LIGHT_SCHEME = lightColorScheme(
    primary = ACCENT_LIGHT,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFD6E4F7),
    onPrimaryContainer = Color(0xFF0B2A52),
    secondary = Color(0xFF4A6382),
    secondaryContainer = Color(0xFFDCE6F3),
    onSecondaryContainer = Color(0xFF14273D),
)

/** Dark colour scheme: the iOS dark accent plus deep blue containers. */
private val DARK_SCHEME = darkColorScheme(
    primary = ACCENT_DARK,
    onPrimary = Color.White,
    primaryContainer = Color(0xFF173A66),
    onPrimaryContainer = Color(0xFFD6E4F7),
    secondary = Color(0xFFA9BED9),
    secondaryContainer = Color(0xFF2A3D55),
    onSecondaryContainer = Color(0xFFDCE6F3),
)

/**
 * The app theme: the same blue accent as the iOS app's AccentColor on every Android version (no
 * wallpaper-based dynamic colour, so the app looks like the other platforms), light/dark from the
 * Settings → Appearance choice.
 * @param theme the user's Light/Dark/System choice.
 */
@Composable
fun SenseCAPTheme(theme: AppTheme, content: @Composable () -> Unit) {
    val dark = when (theme) {
        AppTheme.LIGHT -> false
        AppTheme.DARK -> true
        AppTheme.SYSTEM -> isSystemInDarkTheme()
    }
    val scheme: ColorScheme = if (dark) DARK_SCHEME else LIGHT_SCHEME
    MaterialTheme(colorScheme = scheme, content = content)
}

/** Badge fill colours — the same hex values as SeverityBadge.swift. */
val Severity.badgeColor: Color
    get() = when (this) {
        Severity.GOOD -> Color(0xFF0CA30C)
        Severity.WARNING -> Color(0xFFFAB219)
        Severity.SERIOUS -> Color(0xFFEC835A)
        Severity.CRITICAL -> Color(0xFFD03B3B)
    }

/** Text colour on [badgeColor]. */
val Severity.badgeTextColor: Color
    get() = when (this) {
        Severity.GOOD, Severity.CRITICAL -> Color.White
        Severity.WARNING, Severity.SERIOUS -> Color(0xFF1A1A19)
    }

/** NWS alert severity colours (purple/red/orange/yellow/grey, as on iOS). */
val NWSAlertSeverity.color: Color
    get() = when (this) {
        NWSAlertSeverity.EXTREME -> Color(0xFFAF52DE)
        NWSAlertSeverity.SEVERE -> Color(0xFFFF3B30)
        NWSAlertSeverity.MODERATE -> Color(0xFFFF9500)
        NWSAlertSeverity.MINOR -> Color(0xFFFFCC00)
        NWSAlertSeverity.UNKNOWN -> Color(0xFF8E8E93)
    }

/** The orange the station-health warnings use. */
val WarningOrange = Color(0xFFFF9500)
