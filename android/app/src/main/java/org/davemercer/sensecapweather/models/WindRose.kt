package org.davemercer.sensecapweather.models

import kotlin.math.abs

/**
 * The Wind Rose card's counts — a port of ios/SenseCAP_Weather/Models/WindRose.swift.
 * @property sectors 16 compass sectors (N first, clockwise) × 5 speed bands of reading counts.
 * @property calm readings below [CALM_MPS].
 * @property total all paired readings, calm included.
 */
data class WindRose(val sectors: List<List<Int>>, val calm: Int, val total: Int) {
    /** The sector with the most readings, or null when every sector is empty. */
    val prevailingSector: Int?
        get() {
            val totals = sectors.map { it.sum() }
            val peak = totals.maxOrNull() ?: return null
            return if (peak > 0) totals.indexOf(peak) else null
        }

    companion object {
        /** Number of compass sectors. */
        const val SECTOR_COUNT = 16

        /** Readings below this speed (m/s) count as calm. */
        const val CALM_MPS = 0.5

        /** Lower bound of each speed band, m/s: 0.5–2, 2–4, 4–6, 6–8, ≥ 8. */
        val SPEED_BANDS_MPS = listOf(0.5, 2.0, 4.0, 6.0, 8.0)

        /** Wind Direction measurement_id. */
        const val DIRECTION_ID = "4104"

        /** Wind Speed measurement_id. */
        const val SPEED_ID = "4105"

        /** A direction and a speed are paired when taken within this many seconds of each other. */
        const val PAIR_TOLERANCE_SECONDS: Long = 60

        /** A rose with no readings. */
        val EMPTY = WindRose(List(SECTOR_COUNT) { List(SPEED_BANDS_MPS.size) { 0 } }, 0, 0)

        /**
         * How many readings per measurement to ask SenseCAP for.
         * @param range the rose's range.
         * @return the chart limit for 24h/7d, and 12,000 for a month (a month of 5-minute readings is ~8,700).
         */
        fun limit(range: HistoryRange): Int = when (range) {
            HistoryRange.DAY -> 600
            HistoryRange.WEEK -> 3000
            HistoryRange.MONTH -> 12000
        }

        /**
         * Pairs each speed with the nearest-in-time direction (within 60 s) and bins the pairs.
         * @param directions Wind Direction readings, oldest first.
         * @param speeds Wind Speed readings, oldest first.
         * @return the binned rose.
         */
        fun from(directions: List<HistoryPoint>, speeds: List<HistoryPoint>): WindRose {
            val pairs = mutableListOf<Pair<Double, Double>>()
            var i = 0
            for (s in speeds) {
                val t = s.date.toEpochMilli()
                while (i + 1 < directions.size &&
                    abs(directions[i + 1].date.toEpochMilli() - t) <= abs(directions[i].date.toEpochMilli() - t)
                ) i++
                if (directions.isNotEmpty() && abs(directions[i].date.toEpochMilli() - t) <= PAIR_TOLERANCE_SECONDS * 1000) {
                    pairs.add(directions[i].value to s.value)
                }
            }
            return fromPairs(pairs)
        }

        /**
         * Bins (direction°, speed m/s) pairs into sectors and bands.
         * @param pairs (direction in degrees, any value; speed in m/s ≥ 0).
         * @return the binned rose.
         */
        fun fromPairs(pairs: List<Pair<Double, Double>>): WindRose {
            val sectors = List(SECTOR_COUNT) { IntArray(SPEED_BANDS_MPS.size) }
            var calm = 0
            val width = 360.0 / SECTOR_COUNT
            for ((direction, speed) in pairs) {
                if (speed < CALM_MPS) {
                    calm++
                    continue
                }
                var d = direction % 360
                if (d < 0) d += 360
                val sector = ((d + width / 2) / width).toInt() % SECTOR_COUNT
                val band = SPEED_BANDS_MPS.indexOfLast { speed >= it }.coerceAtLeast(0)
                sectors[sector][band]++
            }
            return WindRose(sectors.map { it.toList() }, calm, pairs.size)
        }
    }
}
