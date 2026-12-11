package org.davemercer.sensecapweather.ui

import android.content.Context
import android.text.format.DateUtils
import org.davemercer.sensecapweather.R
import org.davemercer.sensecapweather.models.MeasurementInfo
import org.davemercer.sensecapweather.models.StationWarning
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.time.format.TextStyle
import java.util.Locale

/** Date/time and label formatting shared by the screens, all in the device's zone and locale. */
object Format {
    private fun zoned(instant: Instant) = instant.atZone(ZoneId.systemDefault())

    /** e.g. "Dec 11, 2026, 3:04:05 PM". */
    fun dateTimeMedium(instant: Instant): String =
        DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM).withLocale(Locale.getDefault()).format(zoned(instant))

    /** e.g. "Dec 11, 2026, 3:04 PM". */
    fun dateShortTime(instant: Instant): String =
        DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT).withLocale(Locale.getDefault()).format(zoned(instant))

    /** e.g. "3:04 PM". */
    fun time(instant: Instant): String =
        DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(Locale.getDefault()).format(zoned(instant))

    /** e.g. "Thu, Dec 11, 3:04 PM" — NWS alert times. */
    fun alertTime(instant: Instant): String =
        DateTimeFormatter.ofPattern(android.text.format.DateFormat.getBestDateTimePattern(Locale.getDefault(), "EEEMMMdjmm"))
            .format(zoned(instant))

    /** A skeleton-pattern date, e.g. "EEE" → "Thu", "MMMd" → "Dec 11". */
    fun pattern(instant: Instant, skeleton: String): String =
        DateTimeFormatter.ofPattern(android.text.format.DateFormat.getBestDateTimePattern(Locale.getDefault(), skeleton))
            .format(zoned(instant))

    /** "yyyy-MM-dd" record day → e.g. "Dec 11, 2026". */
    fun recordDay(day: String): String = runCatching {
        DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(Locale.getDefault()).format(LocalDate.parse(day))
    }.getOrDefault(day)

    /** "Today", "Tomorrow", or the weekday in [skeleton] form. */
    fun dayLabel(context: Context, instant: Instant, skeleton: String = "EEE"): String {
        val today = LocalDate.now()
        return when (zoned(instant).toLocalDate()) {
            today -> context.getString(R.string.today)
            today.plusDays(1) -> context.getString(R.string.tomorrow)
            else -> pattern(instant, skeleton)
        }
    }

    /** Whether two instants fall on the same local day. */
    fun sameDay(a: Instant, b: Instant): Boolean = zoned(a).toLocalDate() == zoned(b).toLocalDate()

    /** A measurement's translated label. */
    fun measurementLabel(context: Context, measurementID: String): String {
        val info = MeasurementInfo.info(measurementID)
        return if (info.labelArg != null) context.getString(info.labelRes, info.labelArg) else context.getString(info.labelRes)
    }

    /** A translated compass point ("NNE" → "NNE"/"NNO" …); unknown text is returned as-is. */
    fun compassPoint(context: Context, point: String): String =
        MeasurementInfo.compassPointRes(point)?.let(context::getString) ?: point

    /** The translated compass point for a bearing. */
    fun compass(context: Context, degrees: Double): String = compassPoint(context, MeasurementInfo.compassLabel(degrees))

    /** The station-health banner's text for one warning (StationHealth.message in Swift). */
    fun warning(context: Context, warning: StationWarning, now: Instant): String = when (warning) {
        is StationWarning.Stale -> {
            val whenText = if (sameDay(warning.since, now)) time(warning.since) else dateShortTime(warning.since)
            val ago = DateUtils.getRelativeTimeSpanString(warning.since.toEpochMilli(), now.toEpochMilli(), DateUtils.MINUTE_IN_MILLIS).toString()
            context.getString(R.string.warning_stale, whenText, ago)
        }
        StationWarning.Offline -> context.getString(R.string.warning_offline)
        is StationWarning.BatteryLow -> warning.percent?.let { context.getString(R.string.warning_battery_percent, it) }
            ?: context.getString(R.string.warning_battery)
    }

    /** The weekday name for day-of-week [index] — unused fallback kept for widget labels. */
    fun weekday(instant: Instant): String = zoned(instant).dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.getDefault())
}
