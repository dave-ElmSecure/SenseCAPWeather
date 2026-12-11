package org.davemercer.sensecapweather.models

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R
import org.json.JSONObject
import java.time.Instant
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

/** NWS alert severity, most severe first; sets the banner's edge colour. */
enum class NWSAlertSeverity(@StringRes val labelRes: Int) {
    EXTREME(R.string.alert_extreme),
    SEVERE(R.string.alert_severe),
    MODERATE(R.string.alert_moderate),
    MINOR(R.string.alert_minor),
    UNKNOWN(R.string.alert_unknown);

    companion object {
        /**
         * @param text NWS's `severity` text.
         * @return the matching severity, or UNKNOWN.
         */
        fun fromNws(text: String?): NWSAlertSeverity = when (text) {
            "Extreme" -> EXTREME
            "Severe" -> SEVERE
            "Moderate" -> MODERATE
            "Minor" -> MINOR
            else -> UNKNOWN
        }
    }
}

/**
 * One National Weather Service alert in force at the station — a port of
 * ios/SenseCAP_Weather/Models/NWSAlert.swift. Text fields are trimmed; [description] and
 * [instruction] are reflowed into paragraphs. NWS text is English only and isn't translated.
 */
data class NWSAlert(
    val id: String,
    val event: String,
    val headline: String,
    val severity: NWSAlertSeverity,
    val starts: Instant?,
    val ends: Instant?,
    val sender: String,
    val area: String,
    val description: String,
    val instruction: String,
) {
    companion object {
        /**
         * Joins NWS's hard-wrapped lines back into paragraphs: blank lines separate paragraphs, runs
         * of spaces/tabs collapse to one space.
         * @param text NWS text, or null.
         * @return paragraphs separated by "\n\n"; "" for null/blank input.
         */
        fun reflow(text: String?): String {
            if (text.isNullOrEmpty()) return ""
            val paragraphs = mutableListOf<String>()
            val current = mutableListOf<String>()
            for (rawLine in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")) {
                val line = rawLine.split(' ', '\t').filter { it.isNotEmpty() }.joinToString(" ")
                if (line.isNotEmpty()) {
                    current.add(line)
                } else if (current.isNotEmpty()) {
                    paragraphs.add(current.joinToString(" "))
                    current.clear()
                }
            }
            if (current.isNotEmpty()) paragraphs.add(current.joinToString(" "))
            return paragraphs.joinToString("\n\n")
        }

        /**
         * @return [value] parsed as an ISO 8601 time with offset, or null.
         */
        private fun date(value: Any?): Instant? = (value as? String)?.let {
            try {
                OffsetDateTime.parse(it).toInstant()
            } catch (_: DateTimeParseException) {
                null
            }
        }

        /**
         * Applies the rules every platform shares to an `/alerts/active` response: drop cancellations,
         * alerts with no event, and alerts already past their end (`ends`, else `expires`); count
         * repeats of the same event + headline once; sort most severe first, then by start (unknown
         * start last), then by response order.
         * @param body the response text.
         * @param now the current time.
         * @return the alerts to show; empty for a malformed body.
         */
        fun normalize(body: String, now: Instant = Instant.now()): List<NWSAlert> {
            val features = try {
                JSONObject(body).optJSONArray("features")
            } catch (_: Exception) {
                null
            } ?: return emptyList()
            val alerts = mutableListOf<NWSAlert>()
            val seen = mutableSetOf<String>()
            for (i in 0 until features.length()) {
                val feature = features.opt(i) as? JSONObject ?: continue
                val props = feature.opt("properties") as? JSONObject ?: continue
                fun text(key: String) = (props.opt(key) as? String).orEmpty().trim()
                if (props.opt("messageType") == "Cancel") continue
                val event = text("event")
                if (event.isEmpty()) continue
                val ends = date(props.opt("ends")) ?: date(props.opt("expires"))
                if (ends != null && !ends.isAfter(now)) continue
                val headline = text("headline")
                if (!seen.add(event + "\u001F" + headline)) continue
                alerts.add(
                    NWSAlert(
                        id = (props.opt("id") as? String) ?: (feature.opt("id") as? String) ?: "$event|$headline",
                        event = event,
                        headline = headline,
                        severity = NWSAlertSeverity.fromNws(props.opt("severity") as? String),
                        starts = date(props.opt("onset")) ?: date(props.opt("effective")),
                        ends = ends,
                        sender = text("senderName"),
                        area = text("areaDesc"),
                        description = reflow(props.opt("description") as? String),
                        instruction = reflow(props.opt("instruction") as? String),
                    ),
                )
            }
            // sortedWith is stable, so ties keep response order.
            return alerts.sortedWith(compareBy<NWSAlert>({ it.severity.ordinal }, { it.starts ?: Instant.MAX }))
        }
    }
}
