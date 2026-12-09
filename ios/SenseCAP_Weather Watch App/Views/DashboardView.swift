import Combine // autoRefreshTimer's inferred type is Combine's Publishers.Autoconnect<Timer.TimerPublisher>
import SwiftUI
import WidgetKit

/// The watch app's only screen — a single scrollable column of the same
/// readings as ios/'s DashboardView tile grid, plus the Air Quality row.
/// No history charts (tap-for-chart doesn't fit a watch screen well) and no
/// forecast screen (see README.md) — this is deliberately just
/// "what does the station say right now."
struct DashboardView: View {
    /// Supplies the credentials used to build a `SenseCAPClient`.
    @Environment(CredentialsStore.self) private var credentialsStore

    /// The latest SenseCAP readings, one per measurement.
    @State private var readings: [Reading] = []
    /// Each measurement's last-24-hours low/high, keyed by measurement_id
    /// (raw units) — fetched alongside `readings`; a failed fetch keeps the
    /// previous values rather than blanking them.
    @State private var dailyExtremes: [String: ValueRange] = [:]
    /// Temperature's and Barometric Pressure's 3-hour trends (raw
    /// units), from the same fetch as `dailyExtremes` and kept the same way.
    @State private var dailyTrends: [String: ValueTrend] = [:]
    /// The station's SenseCAP health (online, battery), or nil until that
    /// fetch first succeeds — feeds the warning lines.
    @State private var stationStatus: StationStatus?
    /// The Air Quality row's 24-hour AQI low/high, or nil if unavailable.
    @State private var airQualityExtremes: ValueRange?
    /// Whether a refresh is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last SenseCAP refresh failed, or nil.
    @State private var errorMessage: String?

    /// Fetches Open-Meteo air-quality data.
    private let airQualityClient = AirQualityClient()
    /// The current Air Quality row's reading, or nil if unavailable.
    @State private var airQualityReading: AirQualityReading?
    /// The station's display name, shown above the readings list.
    @State private var deviceName: String?
    /// The station's SenseCAP position, for the Sun & Moon and Derived rows.
    @State private var devicePosition: DevicePosition?
    /// Fetches National Weather Service alerts for the station's position.
    private let alertsClient = NWSAlertsClient()
    /// The NWS alerts in force for the station's position, most severe
    /// first; empty when there are none or they haven't been checked yet.
    @State private var nwsAlerts: [NWSAlert] = []
    /// Whether the last NWS alerts check failed — shown as a one-line note
    /// so a missing alert row isn't mistaken for "no alerts".
    @State private var nwsAlertsFailed = false

    // Same cadence as ios/'s DashboardView — SenseCAP only refreshes
    // "latest telemetry" every ~5 minutes, so refreshing more often than
    // that would just repeat the same reading.
    /// Fires every 5 minutes to trigger a background refresh, matching how
    /// often SenseCAP's own "latest telemetry" data actually changes.
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    /// A SenseCAP client built from the current credentials, or nil if none
    /// are set.
    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    var body: some View {
        ScrollViewReader { proxy in
        NavigationStack {
            List {
                // Station name, reading time and health warnings as one
                // un-tiled header row. Each used to be its own List row,
                // which on watchOS draws each as a separate rounded tile —
                // and the warnings' TimelineView drew an empty tile even
                // when there were no warnings.
                VStack(alignment: .leading, spacing: 2) {
                    if let deviceName {
                        Text(deviceName)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }

                    if let latest = readings.map(\.time).max() {
                        Text(latest, format: .dateTime.hour().minute())
                            .font(.caption2)
                            .foregroundStyle(.tertiary)
                    }

                    // Re-evaluated every minute, so the "no new readings"
                    // warning appears on time even between refreshes.
                    TimelineView(.periodic(from: .now, by: 60)) { context in
                        let warnings = StationHealth.warnings(
                            latestReading: readings.map(\.time).max(), status: stationStatus, now: context.date)
                        if !warnings.isEmpty {
                            VStack(alignment: .leading, spacing: 2) {
                                ForEach(Array(warnings.enumerated()), id: \.offset) { _, warning in
                                    Label(StationHealth.message(for: warning, now: context.date),
                                          systemImage: warning.systemImage)
                                }
                            }
                            .font(.caption2)
                            .foregroundStyle(.orange)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .listRowBackground(Color.clear)

                if let errorMessage {
                    Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.red)
                        .font(.caption2)
                }

                ForEach(nwsAlerts) { alert in
                    NWSAlertRowView(nwsAlert: alert)
                }

                if nwsAlertsFailed {
                    Label("Couldn't check NWS alerts", systemImage: "exclamationmark.icloud")
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .listRowBackground(Color.clear)
                }

                if readings.isEmpty && !isLoading && errorMessage == nil {
                    Text("No readings available yet.")
                        .foregroundStyle(.secondary)
                }

                ForEach(readings) { reading in
                    ReadingRowView(reading: reading, extremes: dailyExtremes[reading.measurementID],
                                   trend: dailyTrends[reading.measurementID],
                                   feelsLikeC: reading.measurementID == "4097" ? feelsLikeC : nil)
                }

                if let airQualityReading {
                    AirQualityRowView(reading: airQualityReading, extremes: airQualityExtremes)
                }

                if !readings.isEmpty {
                    DerivedRowView(
                        values: Dictionary(readings.map { ($0.measurementID, $0.value) }, uniquingKeysWith: { a, _ in a }),
                        temperatureRange: dailyExtremes["4097"], latitude: devicePosition?.latitude)
                    .id("derived")
                }

                if let devicePosition {
                    SunMoonRowView(position: devicePosition)
                        .id("sunMoon")
                }
            }
            .navigationTitle("Weather")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    if isLoading {
                        ProgressView()
                    }
                }
            }
            .refreshable { await refreshAllDetached() }
            .task { await refreshAllDetached() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refreshAll() }
            }
        }
        // App Store screenshots only (Debug builds, see ScreenshotMode):
        // once readings arrive, scroll to the Derived or Sun & Moon row.
        .onChange(of: readings.isEmpty) { _, isEmpty in
            guard !isEmpty, let target = ScreenshotMode.scrollTarget else { return }
            Task {
                // A moment's delay lets the rows below lay out first.
                try? await Task.sleep(for: .seconds(2))
                proxy.scrollTo(target, anchor: .top)
            }
        }
        }
    }

    /// `.task`/`.refreshable` both await this indirectly via
    /// `refreshAllDetached()` below rather than calling this directly — see
    /// its doc comment for why (mirrors ios/'s DashboardView exactly).
    private func refreshAll() async {
        async let weather: () = refreshReadings()
        async let extremes: () = refreshDailyExtremes()
        async let status: () = refreshStationStatus()
        async let positioned: () = refreshPositionDependents()
        _ = await (weather, extremes, status, positioned)
        updateWidgets()
    }

    /// Shares the current credentials, units and station position with the
    /// widgets (see WidgetConfig.swift), reloading them when that changed.
    private func updateWidgets() {
        // Screenshot runs (Debug only) leave the real widgets' config alone,
        // since it would otherwise pick up ScreenshotMode's stand-in position.
        guard ScreenshotMode.credentials == nil else { return }
        guard let credentials = credentialsStore.credentials else { return }
        if WidgetConfigStore.save(credentials: credentials, position: devicePosition) {
            WidgetCenter.shared.reloadAllTimelines()
        }
    }

    /// See ios/'s DashboardView.refreshAllDetached() doc comment — the same
    /// SwiftUI `.task`/`.refreshable` cancellation pitfall applies here.
    private func refreshAllDetached() async {
        await Task { await refreshAll() }.value
    }

    /// Fetches the latest SenseCAP readings, updating `readings` on success
    /// or `errorMessage` on failure.
    private func refreshReadings() async {
        guard let client else { return }
        isLoading = true
        defer { isLoading = false }
        do {
            readings = try await client.fetchLatestReadings()
            errorMessage = nil
        } catch is CancellationError {
            // A newer refresh superseded this one — leave the screen as is.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    /// Fetches every measurement's 24-hour low/high for the rows. Never
    /// surfaces an error: the low/high line is supplementary, so on failure
    /// the rows keep whatever they last showed (or simply have no line).
    private func refreshDailyExtremes() async {
        guard let client else { return }
        do {
            let summary = try await client.fetchDailySummary()
            dailyExtremes = summary.extremes
            dailyTrends = summary.trends
        } catch {
            // Cancelled or failed — leave the previous values in place.
        }
    }

    /// Fetches the station's SenseCAP health for the warning lines. Never
    /// surfaces an error of its own: on failure the previous status is kept
    /// (the readings-based "no new readings" warning still works without it).
    private func refreshStationStatus() async {
        guard let client else { return }
        do {
            stationStatus = try await client.fetchStationStatus()
        } catch {
            // Cancelled or failed — leave the previous status in place.
        }
    }

    /// The Temperature row's feels-like temperature (°C), from the latest
    /// temperature, humidity, and wind readings — see FeelsLike.swift.
    private var feelsLikeC: Double? {
        func value(_ id: String) -> Double? { readings.first { $0.measurementID == id }?.value }
        guard let air = value("4097") else { return nil }
        return FeelsLike.temperatureC(airC: air, humidity: value("4098"), windMetersPerSecond: value("4105"))
    }

    /// Fetches the station's name and position from SenseCAP, then the two
    /// things that need the position — the NWS alerts and the Air Quality
    /// row — side by side, like ios/'s refreshPositionDependents(). If the
    /// position can't be fetched, the Air Quality row is removed and the
    /// alerts are left as they were.
    private func refreshPositionDependents() async {
        guard let client else { return }
        let info: DeviceInfo
        do {
            info = try await client.fetchDeviceInfo()
        } catch is CancellationError {
            return  // Superseded by a newer refresh.
        } catch {
            airQualityReading = nil
            airQualityExtremes = nil
            return
        }
        deviceName = info.name
        devicePosition = info.position
        async let alerts: () = refreshAlerts(position: info.position)
        async let air: () = refreshAirQuality(position: info.position)
        _ = await (alerts, air)
    }

    /// Fetches the NWS alerts for the station's position. On failure keeps
    /// the alerts already shown and sets `nwsAlertsFailed`; a position
    /// outside NWS coverage simply has no alerts.
    ///
    /// - Parameter position: The station's SenseCAP position.
    private func refreshAlerts(position: DevicePosition) async {
        do {
            nwsAlerts = try await alertsClient.fetchActive(latitude: position.latitude, longitude: position.longitude)
            nwsAlertsFailed = false
        } catch {
            // A refresh superseded mid-flight isn't a real failure.
            if !Task.isCancelled { nwsAlertsFailed = true }
        }
    }

    /// Never surfaces an error to the UI — mirrors ios/'s
    /// refreshAirQuality() (in turn mirroring render_air_quality_tile() on
    /// the web): an Open-Meteo failure just means the row doesn't render.
    ///
    /// - Parameter position: The station's SenseCAP position.
    private func refreshAirQuality(position: DevicePosition) async {
        do {
            let reading = try await airQualityClient.fetchCurrent(
                latitude: position.latitude, longitude: position.longitude
            )
            airQualityReading = reading
            // Best-effort: a failure here only drops the row's low/high line.
            airQualityExtremes = try? await airQualityClient.fetchLast24hAQIRange(
                latitude: position.latitude, longitude: position.longitude
            )
        } catch is CancellationError {
            // Superseded by a newer refresh — leave the row as it is.
        } catch {
            airQualityReading = nil
            airQualityExtremes = nil
        }
    }
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
