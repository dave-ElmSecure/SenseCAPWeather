package org.davemercer.sensecapweather.ui

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Air
import androidx.compose.material.icons.filled.Bedtime
import androidx.compose.material.icons.filled.Cloud
import androidx.compose.material.icons.filled.Co2
import androidx.compose.material.icons.filled.Compress
import androidx.compose.material.icons.filled.DeviceThermostat
import androidx.compose.material.icons.filled.Dehaze
import androidx.compose.material.icons.filled.Navigation
import androidx.compose.material.icons.filled.NightsStay
import androidx.compose.material.icons.filled.Opacity
import androidx.compose.material.icons.filled.Sensors
import androidx.compose.material.icons.filled.Thunderstorm
import androidx.compose.material.icons.filled.Umbrella
import androidx.compose.material.icons.filled.WaterDrop
import androidx.compose.material.icons.filled.WbCloudy
import androidx.compose.material.icons.filled.WbSunny
import androidx.compose.material.icons.filled.AcUnit
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.ui.graphics.vector.ImageVector
import org.davemercer.sensecapweather.models.MeasurementIcon
import org.davemercer.sensecapweather.models.WeatherIconKey

/** The Material symbol for each measurement icon (the iOS app uses SF Symbols). */
val MeasurementIcon.vector: ImageVector
    get() = when (this) {
        MeasurementIcon.THERMOMETER -> Icons.Filled.DeviceThermostat
        MeasurementIcon.HUMIDITY -> Icons.Filled.WaterDrop
        MeasurementIcon.SUN -> Icons.Filled.LightMode
        MeasurementIcon.AIR -> Icons.Filled.Co2
        MeasurementIcon.GAUGE -> Icons.Filled.Compress
        MeasurementIcon.DROP -> Icons.Filled.Opacity
        MeasurementIcon.COMPASS -> Icons.Filled.Navigation
        MeasurementIcon.WIND -> Icons.Filled.Air
        MeasurementIcon.RAIN -> Icons.Filled.Umbrella
        MeasurementIcon.UV -> Icons.Filled.WbSunny
        MeasurementIcon.UNKNOWN -> Icons.Filled.Sensors
    }

/** The Material symbol for each forecast condition. */
val WeatherIconKey.vector: ImageVector
    get() = when (this) {
        WeatherIconKey.STORM -> Icons.Filled.Thunderstorm
        WeatherIconKey.SNOW -> Icons.Filled.AcUnit
        WeatherIconKey.RAIN -> Icons.Filled.Umbrella
        WeatherIconKey.FOG -> Icons.Filled.Dehaze
        WeatherIconKey.CLOUD -> Icons.Filled.Cloud
        WeatherIconKey.CLOUD_MOON -> Icons.Filled.NightsStay
        WeatherIconKey.CLOUD_SUN -> Icons.Filled.WbCloudy
        WeatherIconKey.SUN -> Icons.Filled.WbSunny
        WeatherIconKey.MOON -> Icons.Filled.Bedtime
    }
