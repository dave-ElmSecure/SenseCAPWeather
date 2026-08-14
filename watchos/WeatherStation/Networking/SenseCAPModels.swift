import Foundation

/// Raw decoding shape for GET view_latest_telemetry_data — identical to
/// ios/'s SenseCAPModels.swift. This one has a regular, consistent object
/// shape, so plain Codable is the right tool (contrast with
/// fetchDeviceInfo() in SenseCAPClient.swift, whose view_devices response is
/// a heterogeneous shape parsed with JSONSerialization instead, mirroring
/// how the Python backend treats it as dynamic JSON too).
struct LatestTelemetryResponse: Decodable {
    let code: String
    let msg: String?
    let data: [ChannelData]?
}

struct ChannelData: Decodable {
    let channelIndex: Int?
    let points: [TelemetryPoint]?

    enum CodingKeys: String, CodingKey {
        case channelIndex = "channel_index"
        case points
    }
}

struct TelemetryPoint: Decodable {
    let measurementValue: Double?
    let measurementId: String
    let time: String

    enum CodingKeys: String, CodingKey {
        case measurementValue = "measurement_value"
        case measurementId = "measurement_id"
        case time
    }
}
