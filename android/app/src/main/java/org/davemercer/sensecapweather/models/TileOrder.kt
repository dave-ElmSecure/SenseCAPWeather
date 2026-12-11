package org.davemercer.sensecapweather.models

/**
 * The dashboard's user-chosen tile order and hidden tiles — a port of
 * ios/SenseCAP_Weather/Models/TileOrder.swift. Stored as comma-joined tile IDs (measurement_ids
 * plus [AIR_QUALITY_TILE_ID]).
 */
object TileOrder {
    /** Settings key for the order. */
    const val STORAGE_KEY = "tileOrder"

    /** Settings key for the hidden tiles. */
    const val HIDDEN_STORAGE_KEY = "hiddenTiles"

    /** The Air Quality tile's ID. */
    const val AIR_QUALITY_TILE_ID = "air_quality"

    /** @return [current] with [id] added (at the end) or removed. */
    fun settingHidden(id: String, hidden: Boolean, current: List<String>): List<String> {
        val others = current.filter { it != id }
        return if (hidden) others + id else others
    }

    /** @return the IDs in a stored value (empty entries dropped). */
    fun decode(stored: String): List<String> = stored.split(",").filter { it.isNotEmpty() }

    /** @return the stored form of [ids]. */
    fun encode(ids: List<String>): String = ids.joinToString(",")

    /** Default ordering: measurement priority, Air Quality last. */
    private val defaultComparator: Comparator<String> = Comparator { a, b ->
        when {
            a == AIR_QUALITY_TILE_ID && b == AIR_QUALITY_TILE_ID -> 0
            a == AIR_QUALITY_TILE_ID -> 1
            b == AIR_QUALITY_TILE_ID -> -1
            else -> MeasurementInfo.sortComparator.compare(a, b)
        }
    }

    /**
     * @param ids the tiles on screen.
     * @param saved the stored order.
     * @return saved tiles in saved order, then the rest in default order.
     */
    fun ordered(ids: List<String>, saved: List<String>): List<String> = ids.sortedWith(
        compareBy<String> { saved.indexOf(it).let { i -> if (i < 0) Int.MAX_VALUE else i } }.then(defaultComparator),
    )

    /** @return the order to store after rearranging, keeping IDs not currently on screen. */
    fun saving(displayed: List<String>, previouslySaved: List<String>): List<String> =
        displayed + previouslySaved.filter { it !in displayed }
}
