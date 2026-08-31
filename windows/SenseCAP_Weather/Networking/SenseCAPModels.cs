using System.Text.Json.Serialization;

namespace SenseCAP_Weather.Networking;

/// <summary>
/// Raw decoding shape for GET view_latest_telemetry_data. This one has a
/// regular, consistent object shape, so a plain <c>System.Text.Json</c>
/// record is the right tool (contrast with list_telemetry_data in
/// SenseCAPClient.cs, whose response is a heterogeneous tuple-of-arrays
/// shape that a typed record can't express cleanly — that one is parsed
/// with <c>JsonDocument</c> instead, mirroring how the Python backend
/// treats it as dynamic JSON too).
/// </summary>
/// <param name="Code">SenseCAP's application-level status code; "0" means success.</param>
/// <param name="Msg">Human-readable error message from SenseCAP, present when <paramref name="Code"/> != "0".</param>
/// <param name="Data">One entry per sensor channel, each carrying its own latest points.</param>
public sealed record LatestTelemetryResponse(
    [property: JsonPropertyName("code")][property: JsonRequired] string Code,
    [property: JsonPropertyName("msg")] string? Msg,
    [property: JsonPropertyName("data")] IReadOnlyList<ChannelData>? Data);

/// <summary>One sensor channel's worth of latest telemetry points.</summary>
/// <param name="ChannelIndex">Which channel on the device this data came from.</param>
/// <param name="Points">The latest data point(s) reported for this channel.</param>
public sealed record ChannelData(
    [property: JsonPropertyName("channel_index")] int? ChannelIndex,
    [property: JsonPropertyName("points")] IReadOnlyList<TelemetryPoint>? Points);

/// <summary>One raw measurement reading as SenseCAP reports it.</summary>
/// <param name="MeasurementValue">The raw sensor value, in SenseCAP's own unit for this measurement.</param>
/// <param name="MeasurementId">SenseCAP measurement_id string identifying which sensor this is.</param>
/// <param name="Time">ISO-8601 timestamp the reading was taken at.</param>
public sealed record TelemetryPoint(
    [property: JsonPropertyName("measurement_value")] double? MeasurementValue,
    [property: JsonPropertyName("measurement_id")] string MeasurementId,
    [property: JsonPropertyName("time")] string Time);
