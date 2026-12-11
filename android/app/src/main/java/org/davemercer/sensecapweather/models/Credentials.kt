package org.davemercer.sensecapweather.models

/**
 * The station's SenseCAP credentials — a port of the Swift `Credentials`.
 * @property deviceEUI the station's Device EUI (not secret; 16 hex digits).
 * @property apiID the SenseCAP API ID (secret, stored encrypted).
 * @property apiKey the SenseCAP API key (secret, stored encrypted).
 */
data class Credentials(val deviceEUI: String, val apiID: String, val apiKey: String)
