using System.Text.Json;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using SenseCAP_Weather.Networking;

namespace SenseCAP_WeatherTests.Networking;

/// <summary>
/// Tests for the deserializable models in Networking/SenseCAPModels.cs:
/// full-response decoding, missing-optional-field handling, an
/// application-level error response, a null measurement value, and a
/// missing required field causing decode failure.
/// </summary>
[TestClass]
public sealed class SenseCAPModelsTests
{
    /// <summary>A complete, well-formed response must decode every field correctly, including a nested channel/point.</summary>
    [TestMethod]
    public void DecodesFullResponse()
    {
        const string json = """
        {
            "code": "0",
            "msg": "success",
            "data": [
                {
                    "channel_index": 1,
                    "points": [
                        {"measurement_value": 20.5, "measurement_id": "4097", "time": "2024-01-01T00:00:00.000Z"}
                    ]
                }
            ]
        }
        """;

        var decoded = JsonSerializer.Deserialize<LatestTelemetryResponse>(json)!;
        Assert.AreEqual("0", decoded.Code);
        Assert.AreEqual("success", decoded.Msg);
        Assert.AreEqual(1, decoded.Data?.Count);
        Assert.AreEqual(1, decoded.Data?[0].ChannelIndex);
        var point = decoded.Data?[0].Points?[0];
        Assert.IsNotNull(point);
        Assert.AreEqual("4097", point!.MeasurementId);
        Assert.AreEqual(20.5, point.MeasurementValue);
        Assert.AreEqual("2024-01-01T00:00:00.000Z", point.Time);
    }

    /// <summary>A response with no "msg" and an empty "data" array must decode those optional fields as null/empty rather than failing.</summary>
    [TestMethod]
    public void MissingOptionalFieldsDecodeAsNull()
    {
        const string json = """{"code": "0", "data": []}""";
        var decoded = JsonSerializer.Deserialize<LatestTelemetryResponse>(json)!;
        Assert.IsNull(decoded.Msg);
        Assert.AreEqual(0, decoded.Data?.Count);
    }

    /// <summary>A SenseCAP application-level error response (non-"0" code) must still decode, carrying the error code/message with no data.</summary>
    [TestMethod]
    public void ErrorCodeResponse()
    {
        const string json = """{"code": "1001", "msg": "device not found"}""";
        var decoded = JsonSerializer.Deserialize<LatestTelemetryResponse>(json)!;
        Assert.AreEqual("1001", decoded.Code);
        Assert.AreEqual("device not found", decoded.Msg);
        Assert.IsNull(decoded.Data);
    }

    /// <summary>A point with a null measurement_value must decode MeasurementValue as null rather than failing.</summary>
    [TestMethod]
    public void PointWithNullMeasurementValueDecodesAsNull()
    {
        const string json = """{"measurement_value": null, "measurement_id": "4097", "time": "t"}""";
        var point = JsonSerializer.Deserialize<TelemetryPoint>(json)!;
        Assert.IsNull(point.MeasurementValue);
    }

    /// <summary>A response missing the required "code" field must throw a decoding error.</summary>
    [TestMethod]
    public void MissingCodeThrows()
    {
        const string json = """{"data": []}""";
        Assert.ThrowsException<JsonException>(() => JsonSerializer.Deserialize<LatestTelemetryResponse>(json));
    }
}
