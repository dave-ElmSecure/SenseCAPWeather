import Combine
import SwiftUI

/// Which tile's history chart is open in the sheet — a SenseCAP `Reading`
/// or the Air Quality tile (not a SenseCAP measurement, so it isn't a
/// `Reading`; see ChartSource in HistoryChartView.swift).
private enum SelectedTile: Identifiable {
    /// A SenseCAP measurement tile was tapped.
    case reading(Reading)
    /// The Air Quality tile was tapped; carries the station position its
    /// history chart should query.
    case airQuality(DevicePosition)

    /// Stable identity for `.sheet(item:)` — the measurement_id for a
    /// reading, or the fixed "air_quality" key for the Air Quality tile.
    var id: String {
        switch self {
        case .reading(let reading): return reading.measurementID
        case .airQuality: return "air_quality"
        }
    }
}

/// The main screen — a grid of stat tiles for the latest reading, tap a
/// tile for its history chart. Mirrors current_weather.py, and
/// ios/SenseCAP_Weather/Views/DashboardView.swift almost exactly — the only
/// difference is the toolbar item placement (`.topBarTrailing` doesn't
/// exist on macOS; `.primaryAction` is the cross-platform equivalent that
/// lands it in the window toolbar's trailing area).
struct DashboardView: View {
    /// Supplies the credentials used to build a `SenseCAPClient`.
    @Environment(CredentialsStore.self) private var credentialsStore

    /// The latest SenseCAP readings, one per measurement.
    @State private var readings: [Reading] = []
    /// Each measurement's 24-hour low/high (raw units), keyed by
    /// measurement_id, for the tiles' low/high line. Empty until the first
    /// fetch succeeds; a failed refresh keeps the previous values rather
    /// than blanking them.
    @State private var dailyExtremes: [String: ValueRange] = [:]
    /// Air Temperature's and Barometric Pressure's 3-hour trends (raw
    /// units), keyed by measurement_id — from the same fetch as
    /// `dailyExtremes`, and kept on failure the same way.
    @State private var dailyTrends: [String: ValueTrend] = [:]
    /// The station's SenseCAP health (online, battery), or nil until that
    /// fetch first succeeds — feeds the warning banner.
    @State private var stationStatus: StationStatus?
    /// Tiles switched off on Settings → Tile Order (see TileOrder.swift).
    @AppStorage(TileOrder.hiddenStorageKey) private var hiddenTilesStorage = ""
    /// The Air Quality tile's 24-hour AQI low/high, or nil if unavailable.
    @State private var airQualityExtremes: ValueRange?
    /// Whether a refresh is currently in flight.
    @State private var isLoading = false
    /// Message to show if the last SenseCAP refresh failed, or nil.
    @State private var errorMessage: String?
    /// Which tile's history chart sheet is open, or nil.
    @State private var selectedTile: SelectedTile?
    /// Whether the Settings sheet (Appearance/Units/Change Device) is open —
    /// see SettingsView.swift.
    @State private var showingSettings = false
    /// Whether to show the "reset credentials" confirmation dialog —
    /// declared here rather than in SettingsView since it needs to survive
    /// that sheet's own dismissal (SettingsView dismisses itself before
    /// setting this, so the dialog appears over the dashboard, not a sheet
    /// that's already gone).
    @State private var showingResetConfirmation = false

    /// Fetches Open-Meteo air-quality data.
    private let airQualityClient = AirQualityClient()
    /// The current Air Quality tile's reading, or nil if unavailable.
    @State private var airQualityReading: AirQualityReading?
    /// The station's position, used both for the Air Quality tile's fetch
    /// and its history-chart source.
    @State private var devicePosition: DevicePosition?
    /// The station's display name, shown in the navigation subtitle.
    @State private var deviceName: String?
    /// The user's custom tile order (see TileOrder.swift), set on Settings →
    /// Tile Order; "" until they change it.
    @AppStorage(TileOrder.storageKey) private var tileOrderStorage = ""

    // SenseCAP only refreshes "latest telemetry" every ~5 minutes; matches
    // the cadence the Apache backend's own cache uses (see _cache.py).
    /// Fires every 5 minutes to trigger a background refresh, matching how
    /// often SenseCAP's own "latest telemetry" data actually changes.
    private let autoRefreshTimer = Timer.publish(every: 300, on: .main, in: .common).autoconnect()

    /// Grid column layout for the tile grid: as many 150pt-minimum columns
    /// as fit, each spaced 12pt apart.
    private let columns = [GridItem(.adaptive(minimum: 150), spacing: 12)]

    /// A SenseCAP client built from the current credentials, or nil if none
    /// are set.
    private var client: SenseCAPClient? {
        credentialsStore.credentials.map { SenseCAPClient(credentials: $0) }
    }

    /// Whether the Air Quality tile is showing (it needs both a reading and
    /// the station position its chart queries).
    private var showsAirQualityTile: Bool {
        airQualityReading != nil && devicePosition != nil
    }

    /// The IDs of every tile on the dashboard, in display order: the user's
    /// saved order, then any other tiles in the default order — see
    /// `TileOrder.ordered(_:saved:)`.
    private var orderedTileIDs: [String] {
        var ids = readings.map(\.measurementID)
        if showsAirQualityTile {
            ids.append(TileOrder.airQualityTileID)
        }
        return TileOrder.ordered(ids, saved: TileOrder.decode(tileOrderStorage))
    }

    /// The tiles actually drawn: `orderedTileIDs` minus the hidden ones.
    private var visibleTileIDs: [String] {
        let hidden = Set(TileOrder.decode(hiddenTilesStorage))
        return orderedTileIDs.filter { !hidden.contains($0) }
    }

    /// The Air Temperature tile's feels-like temperature (°C), from the
    /// latest temperature, humidity, and wind readings — see FeelsLike.swift.
    private var feelsLikeC: Double? {
        func value(_ id: String) -> Double? { readings.first { $0.measurementID == id }?.value }
        guard let air = value("4097") else { return nil }
        return FeelsLike.temperatureC(airC: air, humidity: value("4098"), windMetersPerSecond: value("4105"))
    }

    /// The dashboard's tiles as Settings → Tile Order rows, in display order
    /// (hidden ones included, so they can be switched back on).
    private var tileOrderItems: [TileOrderItem] {
        orderedTileIDs.map { id in
            if id == TileOrder.airQualityTileID {
                return TileOrderItem(id: id, label: "Air Quality", systemImage: "aqi.medium")
            }
            let label = readings.first { $0.measurementID == id }?.label ?? MeasurementInfo.info(for: id).label
            return TileOrderItem(id: id, label: label, systemImage: MeasurementInfo.info(for: id).systemImage)
        }
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let latest = readings.map(\.time).max() {
                        Text("As of \(latest.formatted(date: .abbreviated, time: .standard))")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }

                    if let errorMessage {
                        Label(errorMessage, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.red)
                            .font(.footnote)
                    }

                    // Re-evaluated every minute, so the "no new readings"
                    // warning appears on time even between refreshes.
                    TimelineView(.periodic(from: .now, by: 60)) { context in
                        let warnings = StationHealth.warnings(
                            latestReading: readings.map(\.time).max(), status: stationStatus, now: context.date)
                        if !warnings.isEmpty {
                            VStack(alignment: .leading, spacing: 4) {
                                ForEach(Array(warnings.enumerated()), id: \.offset) { _, warning in
                                    Label(StationHealth.message(for: warning, now: context.date),
                                          systemImage: warning.systemImage)
                                }
                            }
                            .font(.footnote)
                            .foregroundStyle(.orange)
                        }
                    }

                    if readings.isEmpty && !isLoading && errorMessage == nil {
                        Text("No readings available yet.")
                            .foregroundStyle(.secondary)
                    }

                    LazyVGrid(columns: columns, spacing: 12) {
                        ForEach(visibleTileIDs, id: \.self) { id in
                            if id == TileOrder.airQualityTileID {
                                if let airQualityReading, let devicePosition {
                                    Button {
                                        selectedTile = .airQuality(devicePosition)
                                    } label: {
                                        AirQualityTileView(reading: airQualityReading, extremes: airQualityExtremes)
                                    }
                                    .buttonStyle(.plain)
                                }
                            } else if let reading = readings.first(where: { $0.measurementID == id }) {
                                Button {
                                    selectedTile = .reading(reading)
                                } label: {
                                    TileView(reading: reading, extremes: dailyExtremes[reading.measurementID],
                                             trend: dailyTrends[reading.measurementID],
                                             feelsLikeC: reading.measurementID == "4097" ? feelsLikeC : nil)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                }
                .padding()
            }
            .navigationTitle("SenseCAP Weather")
            .navigationSubtitle(deviceName ?? "")
            .toolbar {
                ToolbarItem(placement: .primaryAction) {
                    if isLoading {
                        ProgressView()
                            .controlSize(.small)
                    } else {
                        Button {
                            showingSettings = true
                        } label: {
                            Image(systemName: "ellipsis.circle")
                        }
                    }
                }
            }
            .refreshable { await refreshAllDetached() }
            .task { await refreshAllDetached() }
            .onReceive(autoRefreshTimer) { _ in
                Task { await refreshAll() }
            }
            .sheet(item: $selectedTile) { tile in
                switch tile {
                case .reading(let reading):
                    HistoryChartView(source: .sensecap(measurementID: reading.measurementID), label: reading.label)
                        .environment(credentialsStore)
                case .airQuality(let position):
                    HistoryChartView(source: .airQuality(position), label: "Air Quality")
                        .environment(credentialsStore)
                }
            }
            .sheet(isPresented: $showingSettings) {
                SettingsView(showingResetConfirmation: $showingResetConfirmation, tiles: tileOrderItems)
            }
            .confirmationDialog(
                "This clears your saved device EUI and API credentials. You'll be asked for them again.",
                isPresented: $showingResetConfirmation,
                titleVisibility: .visible
            ) {
                Button("Reset", role: .destructive) { credentialsStore.clear() }
                Button("Cancel", role: .cancel) {}
            }
        }
    }

    /// `.task`/`.refreshable` both await this indirectly via `refreshAllDetached()`
    /// below rather than calling this directly — see its doc comment for why.
    private func refreshAll() async {
        async let weather: () = refreshReadings()
        async let extremes: () = refreshDailyExtremes()
        async let status: () = refreshStationStatus()
        async let air: () = refreshAirQuality()
        _ = await (weather, extremes, status, air)
    }

    /// `refreshReadings()` sets `isLoading = true` before its first `await`,
    /// which changes this view's toolbar (spinner vs. menu) mid-refresh. If
    /// that state mutation happens *inside* a task SwiftUI itself owns —
    /// `.task`/`.refreshable`'s own tasks are tied to the view's redraw
    /// cycle — the resulting redraw can invalidate and cancel that very
    /// task before the fetch finishes: pull-to-refresh would show its
    /// spinner, then quietly do nothing (the underlying URLSession call
    /// having been cancelled), since neither `.task` nor `.refreshable`
    /// is meant to be cancelled by the *own* work it's running. Wrapping
    /// the real work in a plain, unstructured `Task` sidesteps this: that
    /// inner task isn't tied to the view's redraw-driven task lifecycle
    /// the way `.task`/`.refreshable`'s own tasks are, so it keeps running
    /// to completion regardless of how many times the body redraws while
    /// it's in flight. (This is a documented SwiftUI behavior, not a bug
    /// in this app's code — see e.g.
    /// https://antongubarenko.substack.com/p/swiftui-refreshable-task-cancellation.)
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
            // A newer refresh (e.g. pull-to-refresh racing the initial
            // .task load) superseded this one — not a real failure, so
            // leave whatever's already on screen alone rather than
            // clobbering it with a spurious "cancelled" error.
        } catch {
            errorMessage = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
        }
    }

    /// Fetches every measurement's 24-hour low/high and the 3-hour trends
    /// for the tiles. Never surfaces an error: these lines are
    /// supplementary, so on failure the tiles keep whatever they last
    /// showed (or simply have no line).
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

    /// Fetches the station's SenseCAP health for the warning banner. Never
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

    /// Never surfaces an error to the UI — mirrors render_air_quality_tile()
    /// on the web (returns "" — no tile at all — on any failure, including
    /// no position on file for this device with SenseCAP). A single missing
    /// tile is low-friction enough not to need its own error banner on top
    /// of the SenseCAP one.
    private func refreshAirQuality() async {
        guard let client else { return }
        do {
            let info = try await client.fetchDeviceInfo()
            // Set as soon as we have it, before the Open-Meteo call below —
            // a transient Air Quality failure shouldn't blank out a device
            // name the title bar already has.
            deviceName = info.name
            let reading = try await airQualityClient.fetchCurrent(
                latitude: info.position.latitude, longitude: info.position.longitude
            )
            devicePosition = info.position
            airQualityReading = reading
            // The low/high line is optional — a failed history fetch just
            // leaves it off rather than dropping the whole tile.
            let history = try? await airQualityClient.fetchHistory(
                latitude: info.position.latitude, longitude: info.position.longitude, range: .day
            )
            airQualityExtremes = history.flatMap { ValueRange(of: $0.map(\.value)) }
        } catch is CancellationError {
            // Superseded by a newer refresh — leave the tile as it is.
        } catch {
            airQualityReading = nil
            airQualityExtremes = nil
            devicePosition = nil
        }
    }
}

#Preview {
    DashboardView()
        .environment(CredentialsStore())
}
