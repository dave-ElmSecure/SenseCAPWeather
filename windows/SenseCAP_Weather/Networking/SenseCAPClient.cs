using System.Net.Http;
using System.Globalization;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using SenseCAP_Weather.Models;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Networking;

/// <summary>Which failure mode a <see cref="SenseCAPException"/> represents.</summary>
public enum SenseCAPErrorKind
{
    /// <summary>SenseCAP responded with a non-200 HTTP status.</summary>
    Http,
    /// <summary>The request couldn't be completed at all (network-level failure).</summary>
    Network,
    /// <summary>The response body couldn't be decoded into the expected shape.</summary>
    Decoding,
    /// <summary>SenseCAP responded 200 but reported an application-level error (its own <c>code</c>/<c>msg</c> fields).</summary>
    Api,
    /// <summary>The response wasn't shaped the way this client expects at all (missing top-level fields, unexpected types).</summary>
    MalformedResponse,
}

/// <summary>Thrown by <see cref="SenseCAPClient"/>'s methods on any request/decode/API-level failure.</summary>
public sealed class SenseCAPException : Exception
{
    /// <summary>Which failure mode this represents.</summary>
    public SenseCAPErrorKind Kind { get; }
    /// <summary>The HTTP status code, when <see cref="Kind"/> is <see cref="SenseCAPErrorKind.Http"/>.</summary>
    public int? HttpStatusCode { get; }

    private SenseCAPException(SenseCAPErrorKind kind, string message, int? httpStatusCode = null, Exception? inner = null)
        : base(message, inner)
    {
        Kind = kind;
        HttpStatusCode = httpStatusCode;
    }

    public static SenseCAPException Http(int statusCode, string? message) =>
        new(SenseCAPErrorKind.Http, message ?? Loc.F("SenseCAP returned HTTP {0}.", statusCode), statusCode);

    public static SenseCAPException Network(Exception inner) =>
        new(SenseCAPErrorKind.Network, Loc.F("Could not reach SenseCAP: {0}", inner.Message), inner: inner);

    public static SenseCAPException Decoding(Exception inner) =>
        new(SenseCAPErrorKind.Decoding, Loc.F("Could not parse SenseCAP's response: {0}", inner.Message), inner: inner);

    public static SenseCAPException Api(string message) => new(SenseCAPErrorKind.Api, message);

    public static SenseCAPException MalformedResponse() =>
        new(SenseCAPErrorKind.MalformedResponse, Loc.T("SenseCAP returned an unexpected response shape."));
}

/// <summary>
/// Talks to the SenseCAP Device Data API directly (no server in between —
/// this app is its own independent platform target, same as the Apache
/// implementation; see the root CLAUDE.md's "Architecture"). Each instance
/// is stateless apart from its credentials/<see cref="HttpClient"/>, so it's
/// safe to construct freely per call site (mirrors the iOS/macOS actor's
/// role — this port has no need for an actor since a plain class with async
/// methods already gives the same "safe to call from anywhere" property in
/// .NET's async model).
/// </summary>
public sealed class SenseCAPClient
{
    /// <summary>SenseCAP Open API base URL used by every request in this client.</summary>
    private const string Host = "https://sensecap.seeed.cc/openapi";
    /// <summary>Device EUI/API ID/API key used to build the query string and Authorization header for every request.</summary>
    private readonly Credentials _credentials;
    /// <summary>The HttpClient used to perform requests — real callers use the shared default; tests inject one built on a stub <see cref="HttpMessageHandler"/>.</summary>
    private readonly HttpClient _httpClient;

    /// <summary>
    /// <paramref name="httpClient"/> defaults to a shared instance for every
    /// real caller; tests inject one backed by a stub
    /// <see cref="HttpMessageHandler"/> so the request-building/response-
    /// parsing code below can be exercised offline.
    /// </summary>
    /// <param name="credentials">Device EUI/API ID/API key to authenticate requests with.</param>
    /// <param name="httpClient">Client to perform requests on. Defaults to a shared instance.</param>
    public SenseCAPClient(Credentials credentials, HttpClient? httpClient = null)
    {
        _credentials = credentials;
        _httpClient = httpClient ?? SharedHttpClient.Instance;
    }

    /// <summary>
    /// Fetches the latest telemetry for the configured device, across every
    /// channel/measurement SenseCAP has for it.
    /// </summary>
    /// <remarks>
    /// If the result includes a Rain Accumulation reading (<c>4213</c>), its
    /// raw SenseCAP value (a running total since the station was last
    /// reset) is replaced with a computed rolling 24-hour total — see
    /// <see cref="RainAccumulation.RollingTotal"/> — via one extra
    /// <see cref="FetchHistoryAsync"/> call. That reading is simply omitted
    /// from the result (not the whole call failed) if that extra fetch
    /// can't be completed.
    /// </remarks>
    /// <returns>A list of <see cref="Reading"/>s, sorted into the app's preferred display order (see <see cref="MeasurementInfo.SortKey"/>).</returns>
    /// <exception cref="SenseCAPException">On any request/decode/API-level failure fetching the latest telemetry itself.</exception>
    /// <exception cref="OperationCanceledException">If <paramref name="cancellationToken"/> was cancelled, including mid-flight during the extra Rain Accumulation history fetch.</exception>
    public async Task<IReadOnlyList<Reading>> FetchLatestReadingsAsync(CancellationToken cancellationToken = default)
    {
        var data = await FetchAsync("view_latest_telemetry_data", new Dictionary<string, string>
        {
            ["device_eui"] = _credentials.DeviceEUI,
        }, cancellationToken).ConfigureAwait(false);

        LatestTelemetryResponse decoded;
        try
        {
            decoded = JsonSerializer.Deserialize<LatestTelemetryResponse>(data)
                ?? throw new JsonException("Empty response body");
        }
        catch (JsonException ex)
        {
            throw SenseCAPException.Decoding(ex);
        }
        if (decoded.Code != "0")
        {
            throw SenseCAPException.Api(decoded.Msg ?? Loc.T("SenseCAP returned an error"));
        }

        var readings = new List<Reading>();
        foreach (var channel in decoded.Data ?? [])
        {
            foreach (var point in channel.Points ?? [])
            {
                if (point.MeasurementValue is not { } value)
                {
                    continue;
                }
                var info = MeasurementInfo.InfoFor(point.MeasurementId);
                var time = DateTimeOffset.TryParse(
                    point.Time, CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var parsed)
                    ? parsed
                    : DateTimeOffset.MinValue;
                readings.Add(new Reading(point.MeasurementId, info.Label, info.Unit, value, time));
            }
        }
        readings.Sort((a, b) => MeasurementInfo.SortKey(a.MeasurementID).CompareTo(MeasurementInfo.SortKey(b.MeasurementID)));

        // Replace SenseCAP's raw since-last-reset Rain Accumulation value
        // (if this reading has one) with a computed rolling 24-hour total —
        // see RainAccumulation.cs. Degrades by omitting the reading
        // entirely (rather than showing the misleading raw value, or
        // failing the whole refresh) if the extra history fetch this needs
        // can't be completed this cycle — same degrade-by-omission approach
        // the dashboard's Air Quality tile uses for its own extra fetch.
        // Catching SenseCAPException specifically (not a bare catch) lets
        // an OperationCanceledException from a cancelled refresh propagate
        // normally rather than being swallowed here.
        var rainIndex = readings.FindIndex(r => r.MeasurementID == RainAccumulation.MeasurementID);
        if (rainIndex >= 0)
        {
            try
            {
                var history = await FetchHistoryAsync(
                    RainAccumulation.MeasurementID, HistoryRange.Day, cancellationToken).ConfigureAwait(false);
                var original = readings[rainIndex];
                readings[rainIndex] = original with
                {
                    Value = RainAccumulation.RollingTotal(history.Select(point => point.Value)),
                };
            }
            catch (SenseCAPException)
            {
                readings.RemoveAt(rainIndex);
            }
        }

        return readings;
    }

    /// <summary>
    /// The station's own registered position and display name (Device
    /// Management API's view_devices — POST + JSON body, unlike the
    /// GET/query-string Device Data API endpoints above, hence the separate
    /// <see cref="PostFetchAsync"/>). Both are fields on the same record,
    /// fetched together in one call — mirrors
    /// apache/cgi-bin/_device_position.py, where get_device_position() and
    /// get_device_name() likewise share one fetch. Position is this app's
    /// single source of truth for "where is the station," used for the Air
    /// Quality tile; name is used for the dashboard's title.
    /// </summary>
    /// <returns>The station's position and (optional) display name.</returns>
    /// <exception cref="SenseCAPException">On any request/decode/API-level failure, including when SenseCAP has no position on file.</exception>
    public async Task<DeviceInfo> FetchDeviceInfoAsync(CancellationToken cancellationToken = default)
    {
        var data = await PostFetchAsync(
            "view_devices", new { device_euis = new[] { _credentials.DeviceEUI } }, cancellationToken).ConfigureAwait(false);
        return ParseDeviceInfo(data, _credentials.DeviceEUI);
    }

    /// <summary>
    /// Parses a <c>view_devices</c> response body into a <see cref="DeviceInfo"/>
    /// — a pure function (no network) so it can be unit tested directly
    /// against crafted JSON, independent of <see cref="PostFetchAsync"/>'s
    /// actual request/response cycle.
    /// </summary>
    /// <param name="data">The raw <c>view_devices</c> response body.</param>
    /// <param name="deviceEUI">The device EUI the request was made for, used only to build a descriptive error message if SenseCAP has no record/position.</param>
    /// <returns>The parsed <see cref="DeviceInfo"/>.</returns>
    /// <exception cref="SenseCAPException">
    /// <see cref="SenseCAPErrorKind.MalformedResponse"/> if the body isn't
    /// parseable JSON with the expected top-level shape,
    /// <see cref="SenseCAPErrorKind.Api"/> if SenseCAP reports an error code
    /// or has no device record/position for <paramref name="deviceEUI"/>.
    /// </exception>
    public static DeviceInfo ParseDeviceInfo(byte[] data, string deviceEUI)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw SenseCAPException.MalformedResponse();
        }
        using var _ = document;
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("code", out var codeElement)
            || codeElement.ValueKind != JsonValueKind.String)
        {
            throw SenseCAPException.MalformedResponse();
        }
        var code = codeElement.GetString();
        if (code != "0")
        {
            var msg = root.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String
                ? msgElement.GetString()
                : null;
            throw SenseCAPException.Api(msg ?? Loc.T("SenseCAP returned an error"));
        }

        if (!root.TryGetProperty("data", out var dataElement) || dataElement.ValueKind != JsonValueKind.Array
            || dataElement.GetArrayLength() == 0)
        {
            throw SenseCAPException.Api(Loc.F("SenseCAP has no device record for {0}", deviceEUI));
        }
        var first = dataElement[0];
        if (!first.TryGetProperty("position", out var positionElement) || positionElement.ValueKind != JsonValueKind.Object
            || !positionElement.TryGetProperty("latitude", out var latElement) || !latElement.TryGetDouble(out var latitude)
            || !positionElement.TryGetProperty("longitude", out var lonElement) || !lonElement.TryGetDouble(out var longitude))
        {
            throw SenseCAPException.Api(Loc.T("SenseCAP has no position on file for this device — set one in the SenseCAP Portal"));
        }

        // An unset name isn't an error, unlike an unset position — the
        // caller just omits it (e.g. the title bar's " - <name>" suffix).
        string? name = null;
        if (first.TryGetProperty("device_name", out var nameElement) && nameElement.ValueKind == JsonValueKind.String)
        {
            var trimmed = nameElement.GetString()?.Trim();
            name = string.IsNullOrEmpty(trimmed) ? null : trimmed;
        }
        return new DeviceInfo(new DevicePosition(latitude, longitude), name);
    }

    /// <summary>
    /// Fetches history for one measurement over a preset range, in
    /// SenseCAP's own raw unit — the history chart converts to the user's
    /// currently-selected display unit at render time (see
    /// <see cref="HistoryPoint"/>'s doc comment), so this deliberately
    /// doesn't bake in a unit here the way <see cref="FetchLatestReadingsAsync"/>
    /// used to.
    /// </summary>
    /// <param name="measurementID">SenseCAP measurement_id string identifying which sensor reading to chart.</param>
    /// <param name="range">Preset lookback window/record-count cap to request.</param>
    /// <param name="cancellationToken">Cancels the request.</param>
    /// <param name="leadIn">Extra history before the range's window (see below); zero by default.</param>
    /// <param name="limit">Record-count cap to use instead of the range's own, or null (the default). The Wind Rose passes <see cref="WindRose.Limit"/>, since a whole month of 5-minute readings (~8,640) is more than the charts' 30-day cap.</param>
    /// <returns>History points ascending by time, in SenseCAP's own raw unit.</returns>
    /// <exception cref="SenseCAPException">On any request/decode/API-level failure.</exception>
    public async Task<IReadOnlyList<HistoryPoint>> FetchHistoryAsync(
        string measurementID, HistoryRange range, CancellationToken cancellationToken = default,
        TimeSpan leadIn = default, int? limit = null)
    {
        var now = DateTimeOffset.UtcNow;
        // leadIn is extra history from *before* the range's own window, for a
        // caller that needs earlier readings to compute the values it plots.
        // Rain Accumulation is the one caller that passes it: each of its
        // plotted points is a 24-hour trailing total, so it needs a further
        // 24 hours of readings behind the window it draws — see
        // RainAccumulation.TrailingTotals. The record-count cap is scaled by
        // the same proportion, so the lead-in can't push the range's own
        // points past the limit.
        var span = range.Span() + (leadIn > TimeSpan.Zero ? leadIn : TimeSpan.Zero);
        var start = now - span;
        var cap = (int)Math.Round((limit ?? range.Limit()) * span.TotalSeconds / range.Span().TotalSeconds);
        var data = await FetchAsync("list_telemetry_data", new Dictionary<string, string>
        {
            ["device_eui"] = _credentials.DeviceEUI,
            ["measurement_id"] = measurementID,
            ["time_start"] = start.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["time_end"] = now.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["limit"] = cap.ToString(CultureInfo.InvariantCulture),
        }, cancellationToken).ConfigureAwait(false);

        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw SenseCAPException.MalformedResponse();
        }
        using var _ = document;
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("code", out var codeElement)
            || codeElement.ValueKind != JsonValueKind.String)
        {
            throw SenseCAPException.MalformedResponse();
        }
        if (codeElement.GetString() != "0")
        {
            var msg = root.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String
                ? msgElement.GetString()
                : null;
            throw SenseCAPException.Api(msg ?? Loc.T("SenseCAP returned an error"));
        }

        // Shape: data.list = [ [[channel_index, measurement_id], ...],
        //                      [[[value, iso_time], ...], ...] ]
        // — one values-array per metadata entry, aligned by index. This is
        // a heterogeneous tuple-of-arrays shape a typed record can't
        // express cleanly, so (like the Python backend) it's walked as
        // dynamic JSON via JsonDocument.
        if (!root.TryGetProperty("data", out var dataElement) || dataElement.ValueKind != JsonValueKind.Object
            || !dataElement.TryGetProperty("list", out var listElement) || listElement.ValueKind != JsonValueKind.Array
            || listElement.GetArrayLength() <= 1 || listElement[1].ValueKind != JsonValueKind.Array)
        {
            return [];
        }

        var points = new List<HistoryPoint>();
        foreach (var series in listElement[1].EnumerateArray())
        {
            if (series.ValueKind != JsonValueKind.Array)
            {
                continue;
            }
            foreach (var entry in series.EnumerateArray())
            {
                if (entry.ValueKind != JsonValueKind.Array || entry.GetArrayLength() != 2)
                {
                    continue;
                }
                if (!entry[0].TryGetDouble(out var rawValue) || entry[1].ValueKind != JsonValueKind.String)
                {
                    continue;
                }
                if (!DateTimeOffset.TryParse(entry[1].GetString(), CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var date))
                {
                    continue;
                }
                points.Add(new HistoryPoint(date, rawValue));
            }
        }
        points.Sort((a, b) => a.Date.CompareTo(b.Date));
        return points;
    }

    /// <summary>Measurement IDs the dashboard's 24-hour low/high line is never computed for in the shared all-measurements pass: Wind Direction ("4104") is a compass bearing, so a numeric min/max (e.g. 3° and 358° for a steady northerly) is meaningless; Rain Accumulation ("4213") is computed separately in <see cref="FetchDailySummaryAsync"/> from the trailing-24h series its tile and chart show, not SenseCAP's raw since-reset counter. Mirrors SenseCAPClient.swift's <c>extremesExcludedMeasurementIDs</c>.</summary>
    public static readonly IReadOnlySet<string> ExtremesExcludedMeasurementIDs = new HashSet<string> { "4104", RainAccumulation.MeasurementID };

    /// <summary>
    /// The Wind Rose for one range: that range's Wind Direction and Wind
    /// Speed history (two requests, made together), paired and binned.
    /// Mirrors the iOS/macOS <c>fetchWindRose(range:)</c>.
    /// </summary>
    /// <param name="range">The lookback window (24 hours, 7 days or 30 days).</param>
    /// <param name="cancellationToken">Cancels both requests.</param>
    /// <returns>The binned rose; its <see cref="WindRose.Total"/> is 0 if the station reported no wind in that window.</returns>
    /// <exception cref="SenseCAPException">If either request fails.</exception>
    public async Task<WindRose> FetchWindRoseAsync(HistoryRange range, CancellationToken cancellationToken = default)
    {
        var limit = WindRose.Limit(range);
        var directions = FetchHistoryAsync(WindRose.DirectionID, range, cancellationToken, limit: limit);
        var speeds = FetchHistoryAsync(WindRose.SpeedID, range, cancellationToken, limit: limit);
        await Task.WhenAll(directions, speeds).ConfigureAwait(false);
        return WindRose.FromSeries(await directions.ConfigureAwait(false), await speeds.ConfigureAwait(false));
    }

    /// <summary>Record cap for <see cref="FetchDailySummaryAsync"/>'s single all-measurements request. SenseCAP applies <c>limit</c> to the total across every measurement (verified: limit=600 over 10 measurements returned only ~5 hours of each), and a station reports about every 5 minutes (288 readings per measurement per day), so 4,000 covers 24 hours for up to 13 measurements.</summary>
    public const int DailyExtremesLimit = 4000;

    /// <summary>
    /// Everything the dashboard tiles derive from the last 24 hours, in
    /// SenseCAP's raw units: each measurement's low/high, and the 3-hour trend
    /// for the measurements in <see cref="Trend.SteadyThresholds"/>. One
    /// <c>list_telemetry_data</c> request with no <c>measurement_id</c> returns
    /// every measurement's history at once; Rain Accumulation's range instead
    /// comes from its trailing-24h totals (a second request with 24 hours of
    /// lead-in), and if only that second request fails everything else is
    /// still returned. Mirrors SenseCAPClient.swift's <c>fetchDailySummary()</c>.
    /// </summary>
    /// <param name="cancellationToken">Cancels the requests.</param>
    /// <returns>The day's ranges and trends; measurements with no readings in the window, or in <see cref="ExtremesExcludedMeasurementIDs"/> (other than Rain's separately computed one), have no range.</returns>
    /// <exception cref="SenseCAPException">If the all-measurements request fails.</exception>
    public async Task<DailySummary> FetchDailySummaryAsync(CancellationToken cancellationToken = default)
    {
        var now = DateTimeOffset.UtcNow;
        var start = now - HistoryRange.Day.Span();
        var data = await FetchAsync("list_telemetry_data", new Dictionary<string, string>
        {
            ["device_eui"] = _credentials.DeviceEUI,
            ["time_start"] = start.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["time_end"] = now.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["limit"] = DailyExtremesLimit.ToString(CultureInfo.InvariantCulture),
        }, cancellationToken).ConfigureAwait(false);
        var summary = ParseDailySummary(data);
        // The same 24 hours also feed the Wind Rose and today's Records line.
        summary.Series = ParseSeries(data);
        var extremes = summary.Extremes;

        try
        {
            var raw = await FetchHistoryAsync(RainAccumulation.MeasurementID, HistoryRange.Day, cancellationToken, RainAccumulation.TrailingWindow).ConfigureAwait(false);
            var totals = RainAccumulation.TrailingTotals(raw, start);
            if (ValueRange.Of(totals.Select(point => point.Value)) is { } rainRange)
            {
                extremes[RainAccumulation.MeasurementID] = rainRange;
            }
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        catch (SenseCAPException)
        {
            // Rain's range is optional — the other tiles still get theirs.
        }
        return summary;
    }

    /// <summary>Every measurement's readings between two moments — one all-measurements <c>list_telemetry_data</c> request. Used by <see cref="RecordsStore"/> to summarize one complete day. Mirrors SenseCAPClient.swift's <c>fetchSeries(start:end:)</c>.</summary>
    /// <param name="start">Window start.</param>
    /// <param name="end">Window end.</param>
    /// <param name="cancellationToken">Cancels the request.</param>
    /// <returns><see cref="ParseSeries"/> of the response.</returns>
    /// <exception cref="SenseCAPException">On any request/API failure.</exception>
    public async Task<Dictionary<string, List<HistoryPoint>>> FetchSeriesAsync(DateTimeOffset start, DateTimeOffset end, CancellationToken cancellationToken = default)
    {
        var data = await FetchAsync("list_telemetry_data", new Dictionary<string, string>
        {
            ["device_eui"] = _credentials.DeviceEUI,
            ["time_start"] = start.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["time_end"] = end.ToUnixTimeMilliseconds().ToString(CultureInfo.InvariantCulture),
            ["limit"] = DailyExtremesLimit.ToString(CultureInfo.InvariantCulture),
        }, cancellationToken).ConfigureAwait(false);
        return ParseSeries(data);
    }

    /// <summary>Parses an all-measurements <c>list_telemetry_data</c> response into each measurement's timestamped readings, ascending (two channels for one measurement merge). Empty if there's no list.</summary>
    /// <param name="data">The raw response body (shape as in <see cref="ParseDailySummary"/>).</param>
    /// <exception cref="SenseCAPException">MalformedResponse if the body isn't a SenseCAP JSON envelope; Api on a non-"0" code.</exception>
    public static Dictionary<string, List<HistoryPoint>> ParseSeries(byte[] data)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw SenseCAPException.MalformedResponse();
        }
        using var _ = document;
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("code", out var codeElement)
            || codeElement.ValueKind != JsonValueKind.String)
        {
            throw SenseCAPException.MalformedResponse();
        }
        if (codeElement.GetString() != "0")
        {
            var msg = root.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String ? msgElement.GetString() : null;
            throw SenseCAPException.Api(msg ?? Loc.T("SenseCAP returned an error"));
        }
        var result = new Dictionary<string, List<HistoryPoint>>();
        if (!root.TryGetProperty("data", out var dataElement) || dataElement.ValueKind != JsonValueKind.Object
            || !dataElement.TryGetProperty("list", out var listElement) || listElement.ValueKind != JsonValueKind.Array
            || listElement.GetArrayLength() <= 1 || listElement[0].ValueKind != JsonValueKind.Array
            || listElement[1].ValueKind != JsonValueKind.Array)
        {
            return result;
        }
        var metadata = listElement[0];
        var seriesLists = listElement[1];
        var count = Math.Min(metadata.GetArrayLength(), seriesLists.GetArrayLength());
        for (var i = 0; i < count; i++)
        {
            var meta = metadata[i];
            if (meta.ValueKind != JsonValueKind.Array || meta.GetArrayLength() < 2 || seriesLists[i].ValueKind != JsonValueKind.Array)
            {
                continue;
            }
            var idElement = meta[1];
            var measurementID = idElement.ValueKind == JsonValueKind.String ? idElement.GetString() : idElement.ToString();
            if (string.IsNullOrEmpty(measurementID))
            {
                continue;
            }
            foreach (var entry in seriesLists[i].EnumerateArray())
            {
                if (entry.ValueKind != JsonValueKind.Array || entry.GetArrayLength() != 2 || !entry[0].TryGetDouble(out var value)
                    || entry[1].ValueKind != JsonValueKind.String
                    || !DateTimeOffset.TryParse(entry[1].GetString(), CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var date))
                {
                    continue;
                }
                if (!result.TryGetValue(measurementID, out var list))
                {
                    result[measurementID] = list = [];
                }
                list.Add(new HistoryPoint(date, value));
            }
        }
        foreach (var list in result.Values)
        {
            list.Sort((a, b) => a.Date.CompareTo(b.Date));
        }
        return result;
    }

    /// <summary>Parses an all-measurements <c>list_telemetry_data</c> response into each measurement's value range — kept for callers/tests that only need the ranges; see <see cref="ParseDailySummary"/>.</summary>
    /// <param name="data">The raw response body.</param>
    /// <returns><see cref="ParseDailySummary"/>'s <c>Extremes</c>.</returns>
    /// <exception cref="SenseCAPException">Whatever <see cref="ParseDailySummary"/> throws.</exception>
    public static Dictionary<string, ValueRange> ParseExtremes(byte[] data) => ParseDailySummary(data).Extremes;

    /// <summary>Parses an all-measurements <c>list_telemetry_data</c> response into each measurement's value range and (for <see cref="Trend.SteadyThresholds"/>' measurements) its 3-hour trend — split out of <see cref="FetchDailySummaryAsync"/> so it can be unit-tested directly. Mirrors SenseCAPClient.swift's <c>parseDailySummary(from:)</c>.</summary>
    /// <param name="data">The raw response body; shape <c>data.list = [ [[channel, measurement_id], ...], [[[value, iso_time], ...], ...] ]</c>, one values-array per metadata entry, aligned by index.</param>
    /// <returns>Ranges keyed by measurement_id, skipping <see cref="ExtremesExcludedMeasurementIDs"/> and series with no numeric values (two channels reporting the same measurement_id are merged); and trends for the measurements with enough history (see <see cref="Trend.From"/>). Both empty if the response has no list.</returns>
    /// <exception cref="SenseCAPException">MalformedResponse if the body isn't a SenseCAP JSON envelope; Api on a non-"0" code.</exception>
    public static DailySummary ParseDailySummary(byte[] data)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw SenseCAPException.MalformedResponse();
        }
        using var _ = document;
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("code", out var codeElement)
            || codeElement.ValueKind != JsonValueKind.String)
        {
            throw SenseCAPException.MalformedResponse();
        }
        if (codeElement.GetString() != "0")
        {
            var msg = root.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String
                ? msgElement.GetString()
                : null;
            throw SenseCAPException.Api(msg ?? Loc.T("SenseCAP returned an error"));
        }

        var result = new Dictionary<string, ValueRange>();
        var trends = new Dictionary<string, ValueTrend>();
        if (!root.TryGetProperty("data", out var dataElement) || dataElement.ValueKind != JsonValueKind.Object
            || !dataElement.TryGetProperty("list", out var listElement) || listElement.ValueKind != JsonValueKind.Array
            || listElement.GetArrayLength() <= 1 || listElement[0].ValueKind != JsonValueKind.Array
            || listElement[1].ValueKind != JsonValueKind.Array)
        {
            return new DailySummary(result, trends);
        }

        var valuesByID = new Dictionary<string, List<double>>();
        var pointsByID = new Dictionary<string, List<HistoryPoint>>();
        var metadata = listElement[0];
        var seriesLists = listElement[1];
        var count = Math.Min(metadata.GetArrayLength(), seriesLists.GetArrayLength());
        for (var i = 0; i < count; i++)
        {
            var meta = metadata[i];
            if (meta.ValueKind != JsonValueKind.Array || meta.GetArrayLength() < 2)
            {
                continue;
            }
            var idElement = meta[1];
            var measurementID = idElement.ValueKind == JsonValueKind.String ? idElement.GetString() : idElement.ToString();
            if (string.IsNullOrEmpty(measurementID) || seriesLists[i].ValueKind != JsonValueKind.Array)
            {
                continue;
            }
            var wantsRange = !ExtremesExcludedMeasurementIDs.Contains(measurementID);
            var wantsTrend = Trend.SteadyThresholds.ContainsKey(measurementID);
            foreach (var entry in seriesLists[i].EnumerateArray())
            {
                if (entry.ValueKind != JsonValueKind.Array || entry.GetArrayLength() != 2 || !entry[0].TryGetDouble(out var value))
                {
                    continue;
                }
                if (wantsRange)
                {
                    if (!valuesByID.TryGetValue(measurementID, out var list))
                    {
                        valuesByID[measurementID] = list = [];
                    }
                    list.Add(value);
                }
                if (wantsTrend && entry[1].ValueKind == JsonValueKind.String
                    && DateTimeOffset.TryParse(entry[1].GetString(), CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out var date))
                {
                    if (!pointsByID.TryGetValue(measurementID, out var points))
                    {
                        pointsByID[measurementID] = points = [];
                    }
                    points.Add(new HistoryPoint(date, value));
                }
            }
        }
        foreach (var (measurementID, points) in pointsByID)
        {
            points.Sort((a, b) => a.Date.CompareTo(b.Date));
            if (Trend.From(points) is { } trend)
            {
                trends[measurementID] = trend;
            }
        }
        foreach (var (measurementID, values) in valuesByID)
        {
            if (ValueRange.Of(values) is { } range)
            {
                result[measurementID] = range;
            }
        }
        return new DailySummary(result, trends);
    }

    /// <summary>The station's own health — online state, battery, report interval — from the Device Management API's <c>view_device_running_status</c> (POST + JSON body, like <see cref="FetchDeviceInfoAsync"/>), for the dashboard's warning banner. Mirrors SenseCAPClient.swift's <c>fetchStationStatus()</c>.</summary>
    /// <param name="cancellationToken">Cancels the request.</param>
    /// <returns>The station's status.</returns>
    /// <exception cref="SenseCAPException">On any request/decode/API-level failure.</exception>
    public async Task<StationStatus> FetchStationStatusAsync(CancellationToken cancellationToken = default)
    {
        var data = await PostFetchAsync(
            "view_device_running_status", new { device_euis = new[] { _credentials.DeviceEUI } }, cancellationToken).ConfigureAwait(false);
        return ParseStationStatus(data);
    }

    /// <summary>Parses a <c>view_device_running_status</c> response (split out for unit tests). Shape: <c>{"code":"0","data":[{"online_status":1,"battery_status":1,"battery_digit":100,"report_frequency":5,...}]}</c> — <c>online_status</c> 1 = online, <c>battery_status</c> 0 = low, <c>report_frequency</c> in minutes (-1 or 0 when unknown).</summary>
    /// <param name="data">The raw response body.</param>
    /// <returns>The first device's status.</returns>
    /// <exception cref="SenseCAPException">MalformedResponse for an unexpected shape (including no device entry); Api on a non-"0" code.</exception>
    public static StationStatus ParseStationStatus(byte[] data)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(data);
        }
        catch (JsonException)
        {
            throw SenseCAPException.MalformedResponse();
        }
        using var _ = document;
        var root = document.RootElement;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("code", out var codeElement)
            || codeElement.ValueKind != JsonValueKind.String)
        {
            throw SenseCAPException.MalformedResponse();
        }
        if (codeElement.GetString() != "0")
        {
            var msg = root.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String
                ? msgElement.GetString()
                : null;
            throw SenseCAPException.Api(msg ?? Loc.T("SenseCAP returned an error"));
        }
        if (!root.TryGetProperty("data", out var devices) || devices.ValueKind != JsonValueKind.Array
            || devices.GetArrayLength() == 0 || devices[0].ValueKind != JsonValueKind.Object)
        {
            throw SenseCAPException.MalformedResponse();
        }
        var device = devices[0];
        int? Int(string name) =>
            device.TryGetProperty(name, out var element) && element.ValueKind == JsonValueKind.Number && element.TryGetInt32(out var number)
                ? number
                : null;
        var frequency = Int("report_frequency") ?? 0;
        return new StationStatus(
            IsOnline: Int("online_status") != 0,
            IsBatteryLow: Int("battery_status") == 0,
            BatteryPercent: Int("battery_digit"),
            ReportIntervalMinutes: frequency > 0 ? frequency : null);
    }

    /// <summary>Attaches an HTTP Basic <c>Authorization</c> header built from <see cref="_credentials"/>.</summary>
    /// <param name="request">The request to add the header to.</param>
    private void Authorize(HttpRequestMessage request)
    {
        var credentialsString = $"{_credentials.ApiID}:{_credentials.ApiKey}";
        var encoded = Convert.ToBase64String(Encoding.UTF8.GetBytes(credentialsString));
        request.Headers.Authorization = new AuthenticationHeaderValue("Basic", encoded);
    }

    /// <summary>
    /// Builds and sends a GET request against one Device Data API endpoint.
    /// </summary>
    /// <param name="endpoint">SenseCAP Device Data API path segment to call.</param>
    /// <param name="query">Query parameters to send.</param>
    /// <returns>The raw response body.</returns>
    /// <exception cref="SenseCAPException">On any request/HTTP-status failure.</exception>
    private async Task<byte[]> FetchAsync(string endpoint, IReadOnlyDictionary<string, string> query, CancellationToken cancellationToken)
    {
        var queryString = string.Join("&", query.Select(kv => $"{Uri.EscapeDataString(kv.Key)}={Uri.EscapeDataString(kv.Value)}"));
        using var request = new HttpRequestMessage(HttpMethod.Get, $"{Host}/{endpoint}?{queryString}");
        Authorize(request);
        return await SendAsync(request, cancellationToken).ConfigureAwait(false);
    }

    /// <summary>
    /// Builds and sends a POST request (JSON body) against one Device
    /// Management API endpoint.
    /// </summary>
    /// <param name="endpoint">SenseCAP Device Management API path segment to call.</param>
    /// <param name="jsonBody">Request body, encoded as JSON.</param>
    /// <returns>The raw response body.</returns>
    /// <exception cref="SenseCAPException">On any request/HTTP-status failure.</exception>
    private async Task<byte[]> PostFetchAsync(string endpoint, object jsonBody, CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, $"{Host}/{endpoint}")
        {
            Content = JsonContent.Create(jsonBody),
        };
        Authorize(request);
        return await SendAsync(request, cancellationToken).ConfigureAwait(false);
    }

    /// <summary>
    /// Performs a fully-built request and validates its response status.
    /// </summary>
    /// <param name="request">The request to send.</param>
    /// <returns>The raw response body, only once a 200 status is confirmed.</returns>
    /// <exception cref="OperationCanceledException">If <paramref name="cancellationToken"/> was cancelled (e.g. a superseded refresh) — not wrapped, so callers can check for it specifically to avoid showing a "Could not reach SenseCAP: cancelled" error over a non-error.</exception>
    /// <exception cref="SenseCAPException"><see cref="SenseCAPErrorKind.Network"/> for any other transport failure, <see cref="SenseCAPErrorKind.Http"/> for a non-200 status.</exception>
    private async Task<byte[]> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
    {
        HttpResponseMessage response;
        try
        {
            response = await _httpClient.SendAsync(request, cancellationToken).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            throw;
        }
        catch (Exception ex)
        {
            throw SenseCAPException.Network(ex);
        }

        using var _ = response;
        var data = await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
        if (!response.IsSuccessStatusCode)
        {
            string? message = null;
            try
            {
                using var document = JsonDocument.Parse(data);
                if (document.RootElement.TryGetProperty("msg", out var msgElement) && msgElement.ValueKind == JsonValueKind.String)
                {
                    message = msgElement.GetString();
                }
            }
            catch (JsonException)
            {
                // Non-JSON error body — fall back to the generic HTTP-status message below.
            }
            throw SenseCAPException.Http((int)response.StatusCode, message);
        }
        return data;
    }
}

/// <summary>
/// The default, process-wide <see cref="HttpClient"/> every real (non-test)
/// networking client in this app uses.
///
/// Built over a <see cref="SocketsHttpHandler"/> with a bounded
/// <see cref="SocketsHttpHandler.PooledConnectionLifetime"/> rather than the
/// parameterless <c>new HttpClient()</c>: a single long-lived HttpClient keeps
/// its pooled connections open indefinitely and so never re-resolves DNS. That
/// is invisible in a short-lived process, but this is a desktop app a user can
/// leave running for days — long enough for one of the hosts it talks to
/// (SenseCAP, api.weather.gov, Open-Meteo) to move behind a new address while
/// the app keeps dialing the old one.
/// </summary>
internal static class SharedHttpClient
{
    public static readonly HttpClient Instance = new(new SocketsHttpHandler
    {
        PooledConnectionLifetime = TimeSpan.FromMinutes(5),
    });
}
