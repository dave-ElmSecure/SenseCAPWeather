import Foundation

/// Raw decoding shape for GET view_latest_telemetry_data. This one has a
/// regular, consistent object shape, so plain Codable is the right tool
/// (contrast with list_telemetry_data in SenseCAPClient.swift, whose
/// response is a heterogeneous tuple-of-arrays shape that Codable can't
/// express cleanly — that one is parsed with JSONSerialization instead,
/// mirroring how the Python backend treats it as dynamic JSON too).
struct LatestTelemetryResponse: Decodable {
    /// SenseCAP's application-level status code; "0" means success.
    let code: String
    /// Human-readable error message from SenseCAP, present when `code` != "0".
    let msg: String?
    /// One entry per sensor channel, each carrying its own latest points.
    let data: [ChannelData]?
}

/// One sensor channel's worth of latest telemetry points.
struct ChannelData: Decodable {
    /// Which channel on the device this data came from.
    let channelIndex: Int?
    /// The latest data point(s) reported for this channel.
    let points: [TelemetryPoint]?

    enum CodingKeys: String, CodingKey {
        case channelIndex = "channel_index"
        case points
    }
}

/// One raw measurement reading as SenseCAP reports it.
struct TelemetryPoint: Decodable {
    /// The raw sensor value, in SenseCAP's own unit for this measurement.
    let measurementValue: Double?
    /// SenseCAP measurement_id string identifying which sensor this is.
    let measurementId: String
    /// ISO-8601 timestamp the reading was taken at.
    let time: String

    enum CodingKeys: String, CodingKey {
        case measurementValue = "measurement_value"
        case measurementId = "measurement_id"
        case time
    }
}
