package org.davemercer.sensecapweather.models

import org.junit.Assert.assertEquals
import org.junit.Test

/** Port of ios/SenseCAP_WeatherTests/Models/TileOrderTests.swift. */
class TileOrderTest {
    @Test fun encodeDecodeRoundTrip() {
        val ids = listOf("4105", "air_quality", "4097")
        assertEquals(ids, TileOrder.decode(TileOrder.encode(ids)))
        assertEquals(emptyList<String>(), TileOrder.decode(""))
        assertEquals(listOf("4097", "4105"), TileOrder.decode("4097,,4105"))
    }

    @Test fun orderedWithNothingSavedUsesDefaultOrder() =
        assertEquals(listOf("4097", "4113", "4105", "air_quality"), TileOrder.ordered(listOf("air_quality", "4105", "4097", "4113"), emptyList()))

    @Test fun orderedFollowsSavedOrderThenDefault() =
        assertEquals(
            listOf("air_quality", "4105", "4097", "4113"),
            TileOrder.ordered(listOf("4097", "4113", "4105", "air_quality"), listOf("air_quality", "9999", "4105")),
        )

    @Test fun savingKeepsOffscreenIDs() =
        assertEquals(listOf("4105", "4097", "air_quality"), TileOrder.saving(listOf("4105", "4097"), listOf("4097", "air_quality", "4105")))

    @Test fun settingHidden() {
        assertEquals(listOf("4105", "4097"), TileOrder.settingHidden("4097", true, listOf("4105")))
        assertEquals(listOf("4097"), TileOrder.settingHidden("4097", true, listOf("4097")))
        assertEquals(listOf("4105"), TileOrder.settingHidden("4097", false, listOf("4097", "4105")))
    }
}
