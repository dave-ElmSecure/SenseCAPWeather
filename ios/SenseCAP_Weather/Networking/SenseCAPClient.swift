import Foundation

/// Failure modes `SenseCAPClient`'s methods can throw.
enum SenseCAPError: LocalizedError {
    /// SenseCAP responded with a non-200 HTTP status; carries the status
    /// code and, when available, an error message parsed from the body.
    case http(Int, String?)
    /// The request couldn't be completed at all (network-level failure).
    case network(Error)
    /// The response body couldn't be decoded into the expected shape.
    case decoding(Error)
    /// SenseCAP responded 200 but reported an application-level error
    /// (its own `code`/`msg` fields).
    case api(String)
    /// The response wasn't shaped the way this client expects at all
    /// (missing top-level fields, unexpected types).
    case malformedResponse

    var errorDescription: String? {
        switch self {
        case .http(let code, let message):
            return message ?? String(localized: "SenseCAP returned HTTP \(code).")
        case .network(let error):
            return String(localized: "Could not reach SenseCAP: \(error.localizedDescription)")
        case .decoding(let error):
            return String(localized: "Could not parse SenseCAP's response: \(error.localizedDescription)")
        case .api(let message):
            return message
        case .malformedResponse:
            return String(localized: "SenseCAP returned an unexpected response shape.")
        }
    }
}

/// Talks to the SenseCAP Device Data API directly (no server in between —
/// this app is its own independent platform target, same as the Apache
/// implementation; see the root CLAUDE.md's "Planned architecture").
/// An actor because URLSession callbacks may resume on arbitrary threads,
/// and because it's a natural fit for a single shared, reusable client.
actor SenseCAPClient {
    /// SenseCAP Open API base URL used by every request in this client.
    private let host = "https://sensecap.seeed.cc/openapi"
    /// Device EUI/API ID/API key used to build the query string and
    /// Authorization header for every request.
    private let credentials: Credentials
    /// Parses SenseCAP's ISO-8601 (with fractional seconds) timestamps.
    private let isoFormatter: ISO8601DateFormatter
    /// The URLSession used to perform requests — real callers use `.shared`;
    /// tests inject a session backed by a stub `URLProtocol`.
    private let urlSession: URLSession

    /// `urlSession` defaults to `.shared` for every real caller; tests
    /// inject a session backed by a stub `URLProtocol` so the request-
    /// building/response-parsing code above can be exercised offline.
    ///
    /// - Parameters:
    ///   - credentials: Device EUI/API ID/API key to authenticate requests with.
    ///   - urlSession: Session to perform requests on. Defaults to `.shared`.
    init(credentials: Credentials, urlSession: URLSession = .shared) {
        self.credentials = credentials
        self.urlSession = urlSession
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        self.isoFormatter = formatter
    }

    /// Fetches the latest telemetry for the configured device, across every
    /// channel/measurement SenseCAP has for it.
    ///
    /// If the result includes a Rain Accumulation reading (`4213`), its raw
    /// SenseCAP value (a running total since the station was last reset) is
    /// replaced with a computed rolling 24-hour total — see
    /// `RainAccumulation.rollingTotal(from:)` — via one extra `fetchHistory`
    /// call. That reading is simply omitted from the result (not the whole
    /// call failed) if that extra fetch can't be completed.
    ///
    /// - Returns: A list of `Reading`s, sorted into the app's preferred
    ///   display order (see `MeasurementInfo.sortKey`).
    /// - Throws: `SenseCAPError` on any request/decode/API-level failure
    ///   fetching the latest telemetry itself; `CancellationError` if the
    ///   task was cancelled, including mid-flight during the extra
    ///   Rain Accumulation history fetch.
    func fetchLatestReadings() async throws -> [Reading] {
        let data = try await fetch(endpoint: "view_latest_telemetry_data", query: [
            "device_eui": credentials.deviceEUI,
        ])

        let decoded: LatestTelemetryResponse
        do {
            decoded = try JSONDecoder().decode(LatestTelemetryResponse.self, from: data)
        } catch {
            throw SenseCAPError.decoding(error)
        }
        guard decoded.code == "0" else {
            throw SenseCAPError.api(decoded.msg ?? String(localized: "SenseCAP returned an error"))
        }

        var readings: [Reading] = []
        for channel in decoded.data ?? [] {
            for point in channel.points ?? [] {
                guard let value = point.measurementValue else { continue }
                let info = MeasurementInfo.info(for: point.measurementId)
                readings.append(
                    Reading(
                        measurementID: point.measurementId,
                        label: info.label,
                        unit: info.unit,
                        value: value,
                        time: isoFormatter.date(from: point.time) ?? .distantPast
                    )
                )
            }
        }
        readings.sort { MeasurementInfo.sortKey($0.measurementID) < MeasurementInfo.sortKey($1.measurementID) }

        // Replace SenseCAP's raw since-last-reset Rain Accumulation value
        // (if this reading has one) with a computed rolling 24-hour total —
        // see RainAccumulation.swift. Degrades by omitting the reading
        // entirely (rather than showing the misleading raw value, or
        // failing the whole refresh) if the extra history fetch this needs
        // can't be completed this cycle — same degrade-by-omission approach
        // `DashboardView.refreshAirQuality()` uses for its own extra fetch.
        if let rainIndex = readings.firstIndex(where: { $0.measurementID == RainAccumulation.measurementID }) {
            do {
                let history = try await fetchHistory(measurementID: RainAccumulation.measurementID, range: .day)
                let original = readings[rainIndex]
                readings[rainIndex] = Reading(
                    measurementID: original.measurementID,
                    label: original.label,
                    unit: original.unit,
                    value: RainAccumulation.rollingTotal(from: history.map(\.value)),
                    time: original.time
                )
            } catch is CancellationError {
                throw CancellationError()
            } catch {
                readings.remove(at: rainIndex)
            }
        }

        return readings
    }

    /// Measurement IDs the dashboard's 24-hour low/high line is never shown
    /// for: Wind Direction ("4104") is a compass bearing, so its numeric
    /// min/max (e.g. 3° and 358° for a steady northerly) is meaningless;
    /// Rain Accumulation ("4213") isn't excluded from the tile, but its
    /// range is computed separately in `fetchDailySummary()` from the
    /// trailing-24h series its chart plots, not from SenseCAP's raw
    /// since-reset counter, so it's left out of the shared all-measurements
    /// pass.
    static let extremesExcludedMeasurementIDs: Set<String> = ["4104", RainAccumulation.measurementID]

    /// The safety cap on records for `fetchDailySummary()`'s single
    /// all-measurements request. SenseCAP applies `limit` to the *total*
    /// across every measurement (verified: limit=600 over 10 measurements
    /// returned only ~5 hours of each), and a station reports roughly every
    /// 5 minutes — 288 readings per measurement per day — so 4,000 covers
    /// 24 hours for up to 13 measurements (this station has 10).
    static let dailyExtremesLimit = 4000

    /// Everything the dashboard tiles derive from the last 24 hours of
    /// history, in SenseCAP's raw units: each measurement's low/high, and
    /// the 3-hour trend for the measurements in `Trend.steadyThresholds`.
    ///
    /// One `list_telemetry_data` request with no `measurement_id` returns
    /// every measurement's history at once (one series per measurement);
    /// ranges and trends both come from that. Rain Accumulation ("4213") is
    /// the exception — see `extremesExcludedMeasurementIDs` — whose range is
    /// the min/max of the same trailing-24h totals its tile and chart show,
    /// which needs its own fetch with a further 24 hours of lead-in. If only
    /// that second fetch fails, everything else is still returned (Rain
    /// just has no range).
    ///
    /// - Returns: The day's ranges and trends. A measurement with no
    ///   readings in the window, or in `extremesExcludedMeasurementIDs`
    ///   (other than Rain's separately computed one), has no range.
    /// - Throws: `SenseCAPError` if the all-measurements request fails;
    ///   `CancellationError` if the task is cancelled.
    func fetchDailySummary() async throws -> DailySummary {
        let now = Date()
        let start = now.addingTimeInterval(-HistoryRange.day.spanSeconds)
        let data = try await fetch(endpoint: "list_telemetry_data", query: [
            "device_eui": credentials.deviceEUI,
            "time_start": String(Int((start.timeIntervalSince1970 * 1000).rounded())),
            "time_end": String(Int((now.timeIntervalSince1970 * 1000).rounded())),
            "limit": String(Self.dailyExtremesLimit),
        ])
        var summary = try Self.parseDailySummary(from: data)
        // The same 24 hours also feed the Wind Rose and today's Records line.
        summary.series = try Self.parseSeries(from: data)

        do {
            let raw = try await fetchHistory(
                measurementID: RainAccumulation.measurementID,
                range: .day,
                leadInSeconds: RainAccumulation.trailingWindowSeconds
            )
            let totals = RainAccumulation.trailingTotals(from: raw, displayStart: start)
            if let range = ValueRange(of: totals.map(\.value)) {
                summary.extremes[RainAccumulation.measurementID] = range
            }
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            // Rain's range is optional — the other tiles still get theirs.
        }
        return summary
    }

    /// Parses an all-measurements `list_telemetry_data` response into each
    /// measurement's value range. Kept for callers/tests that only need the
    /// ranges; see `parseDailySummary(from:)`.
    ///
    /// - Parameter data: The raw response body.
    /// - Returns: `parseDailySummary(from:)`'s `extremes`.
    /// - Throws: Whatever `parseDailySummary(from:)` throws.
    static func parseExtremes(from data: Data) throws -> [String: ValueRange] {
        try parseDailySummary(from: data).extremes
    }

    /// Parses an all-measurements `list_telemetry_data` response into each
    /// measurement's value range and (for the measurements in
    /// `Trend.steadyThresholds`) its 3-hour trend. Split out of
    /// `fetchDailySummary()` so it can be unit-tested directly.
    ///
    /// - Parameter data: The raw response body. Shape: `data.list =
    ///   [ [[channel, measurement_id], ...], [[[value, iso_time], ...], ...] ]`
    ///   — one values-array per metadata entry, aligned by index.
    /// - Returns: Ranges keyed by measurement_id, skipping
    ///   `extremesExcludedMeasurementIDs` and series with no numeric values
    ///   (two series for one measurement_id — two channels — merge into one
    ///   range); and trends keyed the same way, for the measurements that
    ///   have enough history (see `Trend.trend(from:)`). Both empty if the
    ///   response has no list.
    /// - Throws: `SenseCAPError.malformedResponse` if the body isn't a
    ///   SenseCAP JSON envelope; `SenseCAPError.api` on a non-"0" code.
    static func parseDailySummary(from data: Data) throws -> DailySummary {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = root["code"] as? String
        else {
            throw SenseCAPError.malformedResponse
        }
        guard code == "0" else {
            throw SenseCAPError.api(root["msg"] as? String ?? "SenseCAP returned an error")
        }
        guard
            let dataDict = root["data"] as? [String: Any],
            let list = dataDict["list"] as? [Any],
            list.count > 1,
            let metadata = list[0] as? [[Any]],
            let seriesLists = list[1] as? [[Any]]
        else {
            return DailySummary(extremes: [:], trends: [:])
        }

        let isoFormatter = ISO8601DateFormatter()
        isoFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        var valuesByID: [String: [Double]] = [:]
        var pointsByID: [String: [(date: Date, value: Double)]] = [:]
        for (meta, series) in zip(metadata, seriesLists) {
            guard meta.count > 1 else { continue }
            let measurementID = (meta[1] as? String) ?? (meta[1] as? NSNumber)?.stringValue ?? ""
            guard !measurementID.isEmpty else { continue }
            let wantsRange = !extremesExcludedMeasurementIDs.contains(measurementID)
            let wantsTrend = Trend.steadyThresholds[measurementID] != nil
            for entry in series {
                guard let pair = entry as? [Any], pair.count == 2,
                      let value = (pair[0] as? NSNumber)?.doubleValue else { continue }
                if wantsRange {
                    valuesByID[measurementID, default: []].append(value)
                }
                if wantsTrend, let time = pair[1] as? String, let date = isoFormatter.date(from: time) {
                    pointsByID[measurementID, default: []].append((date: date, value: value))
                }
            }
        }
        let trends = pointsByID.compactMapValues { points in
            Trend.trend(from: points.sorted { $0.date < $1.date })
        }
        return DailySummary(extremes: valuesByID.compactMapValues { ValueRange(of: $0) }, trends: trends)
    }

    /// Every measurement's readings between two moments — one
    /// all-measurements `list_telemetry_data` request. Used by
    /// `RecordsStore` to summarize one complete day.
    ///
    /// - Parameters:
    ///   - start: Window start (inclusive).
    ///   - end: Window end.
    /// - Returns: `parseSeries(from:)` of the response.
    /// - Throws: `SenseCAPError` on any request/API failure.
    func fetchSeries(start: Date, end: Date) async throws -> [String: [TimedValue]] {
        let data = try await fetch(endpoint: "list_telemetry_data", query: [
            "device_eui": credentials.deviceEUI,
            "time_start": String(Int((start.timeIntervalSince1970 * 1000).rounded())),
            "time_end": String(Int((end.timeIntervalSince1970 * 1000).rounded())),
            "limit": String(Self.dailyExtremesLimit),
        ])
        return try Self.parseSeries(from: data)
    }

    /// Parses an all-measurements `list_telemetry_data` response into each
    /// measurement's timestamped readings.
    ///
    /// - Parameter data: The raw response body (shape as in `parseDailySummary(from:)`).
    /// - Returns: Readings keyed by measurement_id, each ascending by date;
    ///   two channels for one measurement merge. Empty if there's no list.
    /// - Throws: `SenseCAPError.malformedResponse` if the body isn't a
    ///   SenseCAP JSON envelope; `SenseCAPError.api` on a non-"0" code.
    static func parseSeries(from data: Data) throws -> [String: [TimedValue]] {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = root["code"] as? String
        else {
            throw SenseCAPError.malformedResponse
        }
        guard code == "0" else {
            throw SenseCAPError.api(root["msg"] as? String ?? "SenseCAP returned an error")
        }
        guard
            let dataDict = root["data"] as? [String: Any],
            let list = dataDict["list"] as? [Any],
            list.count > 1,
            let metadata = list[0] as? [[Any]],
            let seriesLists = list[1] as? [[Any]]
        else {
            return [:]
        }
        let isoFormatter = ISO8601DateFormatter()
        isoFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let plainFormatter = ISO8601DateFormatter()
        var result: [String: [TimedValue]] = [:]
        for (meta, series) in zip(metadata, seriesLists) {
            guard meta.count > 1 else { continue }
            let measurementID = (meta[1] as? String) ?? (meta[1] as? NSNumber)?.stringValue ?? ""
            guard !measurementID.isEmpty else { continue }
            for entry in series {
                guard let pair = entry as? [Any], pair.count == 2,
                      let value = (pair[0] as? NSNumber)?.doubleValue,
                      let time = pair[1] as? String,
                      let date = isoFormatter.date(from: time) ?? plainFormatter.date(from: time) else { continue }
                result[measurementID, default: []].append(TimedValue(date: date, value: value))
            }
        }
        return result.mapValues { $0.sorted { $0.date < $1.date } }
    }

    /// The station's own health — online state, battery, report interval —
    /// from the Device Management API's `view_device_running_status` (POST +
    /// JSON body, like `fetchDeviceInfo()`), for the dashboard's warning
    /// banner.
    ///
    /// - Returns: The station's status.
    /// - Throws: `SenseCAPError` on any request/decode/API-level failure.
    func fetchStationStatus() async throws -> StationStatus {
        let data = try await postFetch(endpoint: "view_device_running_status",
                                       jsonBody: ["device_euis": [credentials.deviceEUI]])
        return try Self.parseStationStatus(from: data)
    }

    /// Parses a `view_device_running_status` response (split out for unit
    /// tests). Shape: `{"code":"0","data":[{"online_status":1,
    /// "battery_status":1,"battery_digit":100,"report_frequency":5,...}]}` —
    /// `online_status` 1 = online, `battery_status` 0 = low, and
    /// `report_frequency` in minutes (-1 or 0 when unknown).
    ///
    /// - Parameter data: The raw response body.
    /// - Returns: The first device's status.
    /// - Throws: `SenseCAPError.malformedResponse` for an unexpected shape
    ///   (including no device entry); `SenseCAPError.api` on a non-"0" code.
    static func parseStationStatus(from data: Data) throws -> StationStatus {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = root["code"] as? String
        else {
            throw SenseCAPError.malformedResponse
        }
        guard code == "0" else {
            throw SenseCAPError.api(root["msg"] as? String ?? "SenseCAP returned an error")
        }
        guard let devices = root["data"] as? [[String: Any]], let device = devices.first else {
            throw SenseCAPError.malformedResponse
        }
        let frequency = (device["report_frequency"] as? NSNumber)?.intValue ?? 0
        return StationStatus(
            isOnline: (device["online_status"] as? NSNumber)?.intValue != 0,
            isBatteryLow: (device["battery_status"] as? NSNumber)?.intValue == 0,
            batteryPercent: (device["battery_digit"] as? NSNumber)?.intValue,
            reportIntervalMinutes: frequency > 0 ? frequency : nil
        )
    }

    /// The station's own registered position and display name (Device
    /// Management API's view_devices — POST + JSON body, unlike the
    /// GET/query-string Device Data API endpoints above, hence the separate
    /// postFetch()). Both are fields on the same record, fetched together
    /// in one call — mirrors apache/cgi-bin/_device_position.py, where
    /// get_device_position() and get_device_name() likewise share one
    /// fetch (there, one cached fetch+cache entry; this app has no on-disk
    /// cache, but DashboardView only calls this once per refresh cycle
    /// rather than per tile, which is the same "don't refetch per use"
    /// intent). Position is this app's single source of truth for "where
    /// is the station," used for the Air Quality tile; name is used for
    /// the dashboard's title bar.
    ///
    /// - Returns: The station's position and (optional) display name.
    /// - Throws: `SenseCAPError` on any request/decode/API-level failure,
    ///   including when SenseCAP has no position on file.
    func fetchDeviceInfo() async throws -> DeviceInfo {
        let data = try await postFetch(endpoint: "view_devices", jsonBody: ["device_euis": [credentials.deviceEUI]])
        // ScreenshotMode can swap in another position/name (Debug builds only).
        return ScreenshotMode.deviceInfo(overriding: try Self.parseDeviceInfo(from: data, deviceEUI: credentials.deviceEUI))
    }

    /// Parses a `view_devices` response body into a `DeviceInfo` — pulled
    /// out of `fetchDeviceInfo()` as a pure function (no network, no actor
    /// isolation needed) so it can be unit tested directly against crafted
    /// JSON, independent of `postFetch()`'s actual request/response cycle.
    ///
    /// - Parameters:
    ///   - data: The raw `view_devices` response body.
    ///   - deviceEUI: The device EUI the request was made for, used only to
    ///     build a descriptive error message if SenseCAP has no record/position.
    /// - Returns: The parsed `DeviceInfo`.
    /// - Throws: `SenseCAPError.malformedResponse` if the body isn't
    ///   parseable JSON with the expected top-level shape,
    ///   `SenseCAPError.api` if SenseCAP reports an error code or has no
    ///   device record/position for `deviceEUI`.
    static func parseDeviceInfo(from data: Data, deviceEUI: String) throws -> DeviceInfo {
        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = root["code"] as? String
        else {
            throw SenseCAPError.malformedResponse
        }
        guard code == "0" else {
            throw SenseCAPError.api(root["msg"] as? String ?? "SenseCAP returned an error")
        }
        guard
            let devices = root["data"] as? [[String: Any]],
            let first = devices.first
        else {
            throw SenseCAPError.api(String(localized: "SenseCAP has no device record for \(deviceEUI)"))
        }
        guard
            let position = first["position"] as? [String: Any],
            let latitude = position["latitude"] as? Double,
            let longitude = position["longitude"] as? Double
        else {
            throw SenseCAPError.api(String(localized: "SenseCAP has no position on file for this device — set one in the SenseCAP Portal"))
        }

        // An unset name isn't an error, unlike an unset position — the
        // caller just omits it (e.g. the title bar's " - <name>" suffix).
        let name = first["device_name"] as? String
        let trimmedName = name?.trimmingCharacters(in: .whitespacesAndNewlines)
        return DeviceInfo(
            position: DevicePosition(latitude: latitude, longitude: longitude),
            name: (trimmedName?.isEmpty ?? true) ? nil : trimmedName
        )
    }

    /// Fetches history for one measurement over a preset range, in
    /// SenseCAP's own raw unit — HistoryChartView converts to the user's
    /// currently-selected display unit at render time (see HistoryPoint's
    /// doc comment), so this deliberately doesn't bake in a unit here the
    /// way `fetchLatestReadings()` used to.
    ///
    /// - Parameters:
    ///   - measurementID: SenseCAP measurement_id string identifying which
    ///     sensor reading to chart.
    ///   - range: Preset lookback window/record-count cap to request.
    ///   - leadInSeconds: Extra history to fetch from *before* `range`'s own
    ///     window, for a caller that needs earlier readings to compute the
    ///     values it plots. Defaults to 0 (fetch exactly the range).
    ///     Rain Accumulation is the one caller that passes a non-zero value:
    ///     each of its plotted points is a 24-hour trailing total, so it
    ///     needs a further 24 hours of readings behind the window it draws —
    ///     see `RainAccumulation.trailingTotals(from:window:displayStart:)`.
    ///     The record-count cap is scaled by the same proportion, so the
    ///     lead-in can't push the range's own points past the limit.
    ///   - limit: Record-count cap to use instead of `range.limit`, or nil
    ///     (the default) for the range's own. The Wind Rose passes
    ///     `WindRose.limit(for:)`, since a whole month of 5-minute readings
    ///     (~8,640) is more than the charts' 30-day cap.
    /// - Returns: History points ascending by time, in SenseCAP's own raw unit.
    /// - Throws: `SenseCAPError` on any request/decode/API-level failure.
    func fetchHistory(measurementID: String, range: HistoryRange, leadInSeconds: TimeInterval = 0,
                      limit limitOverride: Int? = nil) async throws -> [HistoryPoint] {
        let now = Date()
        let span = range.spanSeconds + max(0, leadInSeconds)
        let start = now.addingTimeInterval(-span)
        let limit = Int((Double(limitOverride ?? range.limit) * span / range.spanSeconds).rounded())
        let data = try await fetch(endpoint: "list_telemetry_data", query: [
            "device_eui": credentials.deviceEUI,
            "measurement_id": measurementID,
            "time_start": String(Int((start.timeIntervalSince1970 * 1000).rounded())),
            "time_end": String(Int((now.timeIntervalSince1970 * 1000).rounded())),
            "limit": String(limit),
        ])

        guard
            let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let code = root["code"] as? String
        else {
            throw SenseCAPError.malformedResponse
        }
        guard code == "0" else {
            throw SenseCAPError.api(root["msg"] as? String ?? "SenseCAP returned an error")
        }

        // Shape: data.list = [ [[channel_index, measurement_id], ...],
        //                      [[[value, iso_time], ...], ...] ]
        // — one values-array per metadata entry, aligned by index. This is
        // a heterogeneous tuple-of-arrays shape Codable can't express
        // cleanly, so (like the Python backend) it's walked as dynamic JSON.
        guard
            let dataDict = root["data"] as? [String: Any],
            let list = dataDict["list"] as? [Any],
            list.count > 1,
            let seriesLists = list[1] as? [[Any]]
        else {
            return []
        }

        var points: [HistoryPoint] = []
        for series in seriesLists {
            for entry in series {
                guard
                    let pair = entry as? [Any], pair.count == 2,
                    let rawValue = (pair[0] as? NSNumber)?.doubleValue,
                    let isoTime = pair[1] as? String,
                    let date = isoFormatter.date(from: isoTime)
                else { continue }
                points.append(HistoryPoint(date: date, value: rawValue))
            }
        }
        points.sort { $0.date < $1.date }
        return points
    }

    /// The Wind Rose for one range: that range's Wind Direction and Wind
    /// Speed history (two requests, made together), paired and binned.
    ///
    /// - Parameter range: The lookback window (24 hours, 7 days or 30 days).
    /// - Returns: The binned rose; `WindRose.empty`-shaped (total 0) if the
    ///   station reported no wind in that window.
    /// - Throws: `SenseCAPError` if either request fails.
    func fetchWindRose(range: HistoryRange) async throws -> WindRose {
        let limit = WindRose.limit(for: range)
        async let directions = fetchHistory(measurementID: WindRose.directionID, range: range, limit: limit)
        async let speeds = fetchHistory(measurementID: WindRose.speedID, range: range, limit: limit)
        func timed(_ points: [HistoryPoint]) -> [TimedValue] { points.map { TimedValue(date: $0.date, value: $0.value) } }
        return try await WindRose(directions: timed(directions), speeds: timed(speeds))
    }

    /// Attaches an HTTP Basic `Authorization` header built from `credentials`.
    ///
    /// - Parameter request: The request to add the header to, modified in place.
    private func authorize(_ request: inout URLRequest) {
        let credentialsString = "\(credentials.apiID):\(credentials.apiKey)"
        let encoded = Data(credentialsString.utf8).base64EncodedString()
        request.setValue("Basic \(encoded)", forHTTPHeaderField: "Authorization")
    }

    /// Builds and sends a GET request against one Device Data API endpoint.
    ///
    /// - Parameters:
    ///   - endpoint: SenseCAP Device Data API path segment to call.
    ///   - query: Query parameters to send.
    /// - Returns: The raw response body.
    /// - Throws: `SenseCAPError` on any request/HTTP-status failure.
    private func fetch(endpoint: String, query: [String: String]) async throws -> Data {
        var components = URLComponents(string: "\(host)/\(endpoint)")!
        components.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }

        var request = URLRequest(url: components.url!)
        authorize(&request)
        return try await send(request)
    }

    /// Builds and sends a POST request (JSON body) against one Device
    /// Management API endpoint.
    ///
    /// - Parameters:
    ///   - endpoint: SenseCAP Device Management API path segment to call.
    ///   - jsonBody: Request body, encoded as JSON.
    /// - Returns: The raw response body.
    /// - Throws: `SenseCAPError` on any request/HTTP-status failure.
    private func postFetch(endpoint: String, jsonBody: [String: Any]) async throws -> Data {
        var request = URLRequest(url: URL(string: "\(host)/\(endpoint)")!)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: jsonBody)
        authorize(&request)
        return try await send(request)
    }

    /// Performs a fully-built request and validates its response status.
    ///
    /// - Parameter request: The request to send.
    /// - Returns: The raw response body, only once a 200 status is confirmed.
    /// - Throws: `CancellationError` if the request was cancelled (e.g. a
    ///   superseded refresh), `SenseCAPError.network` for any other
    ///   transport failure, `SenseCAPError.malformedResponse` if the
    ///   response isn't HTTP, `SenseCAPError.http` for a non-200 status.
    private func send(_ request: URLRequest) async throws -> Data {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await urlSession.data(for: request)
        } catch let urlError as URLError where urlError.code == .cancelled {
            // Rethrow as Swift's own cancellation signal rather than
            // wrapping in .network — a cancelled request (e.g. a
            // pull-to-refresh superseding an in-flight .task load) isn't a
            // real failure, and callers check for CancellationError
            // specifically to avoid showing a "Could not reach SenseCAP:
            // cancelled" error over a non-error.
            throw CancellationError()
        } catch {
            throw SenseCAPError.network(error)
        }

        guard let http = response as? HTTPURLResponse else {
            throw SenseCAPError.malformedResponse
        }
        guard http.statusCode == 200 else {
            let message = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["msg"] as? String
            throw SenseCAPError.http(http.statusCode, message)
        }
        return data
    }
}
