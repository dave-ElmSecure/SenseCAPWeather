package org.davemercer.sensecapweather.models

import androidx.annotation.StringRes
import org.davemercer.sensecapweather.R
import java.time.Instant

/**
 * One tile's latest value — a port of ios/SenseCAP_Weather/Models/Reading.swift.
 * @property measurementID SenseCAP measurement_id, e.g. "4097"; unique per tile.
 * @property unit SenseCAP's own unit string ("" for none).
 * @property value the raw value in SenseCAP's unit (converted only at display time).
 * @property time when the station took it.
 */
data class Reading(val measurementID: String, val unit: String, val value: Double, val time: Instant)

/**
 * The lowest and highest of a set of values.
 * @property min the smallest value.
 * @property max the largest value (≥ min).
 */
data class ValueRange(val min: Double, val max: Double) {
    companion object {
        /**
         * @param values any values.
         * @return their range, or null when there are none.
         */
        fun of(values: Iterable<Double>): ValueRange? {
            var low = Double.POSITIVE_INFINITY
            var high = Double.NEGATIVE_INFINITY
            for (v in values) {
                if (v < low) low = v
                if (v > high) high = v
            }
            return if (low <= high) ValueRange(low, high) else null
        }
    }
}

/**
 * One point of a history series.
 * @property date when the reading was taken.
 * @property value the raw value in SenseCAP's unit.
 */
data class HistoryPoint(val date: Instant, val value: Double)

/**
 * The history chart's range choices.
 * @property storageValue the iOS raw value ("24h"/"7d"/"30d"), used when the choice is stored.
 * @property labelRes the picker label.
 * @property spanSeconds how far back the range reaches.
 * @property limit how many readings to ask SenseCAP for (enough for 5-minute readings across the span).
 */
enum class HistoryRange(val storageValue: String, @StringRes val labelRes: Int, val spanSeconds: Long, val limit: Int) {
    DAY("24h", R.string.range_24_hours, 24L * 3600, 600),
    WEEK("7d", R.string.range_1_week, 7L * 24 * 3600, 3000),
    MONTH("30d", R.string.range_1_month, 30L * 24 * 3600, 6000);

    companion object {
        /**
         * @param value a stored [storageValue], or null/unknown.
         * @return the matching range, else [DAY].
         */
        fun fromStorage(value: String?): HistoryRange = entries.firstOrNull { it.storageValue == value } ?: DAY
    }
}
